"""Google OAuth 2.0 authentication and encrypted token lifecycle for Gmail."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any
from urllib.parse import urlencode

import httpx
from sqlalchemy.orm import Session

from app.config import settings
from app.integrations.base import (
    AuthenticationRequiredError,
    ExternalAPIError,
    IntegrationConfigError,
    IntegrationStatus,
    OAuthStateError,
    ResilientHttpClient,
    ensure_integration_connection,
    ensure_utc,
)
from app.models import IntegrationConnection, OAuthState, utcnow
from app.security import (
    decrypt_secret,
    encrypt_secret,
    generate_oauth_state,
    generate_pkce_pair,
)

logger = logging.getLogger("lifesync.integrations.gmail.auth")

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_REVOKE_URL = "https://oauth2.googleapis.com/revoke"

# Minimum necessary scope to read Gmail messages, threads, and profile email/historyId.
GMAIL_SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]


class GmailOAuthManager:
    """Manages Google OAuth 2.0 authorization URLs, callbacks, token encryption, and refresh."""

    provider = "gmail"

    def __init__(self, http_client: httpx.Client | None = None, backoff_base: float = 0.5) -> None:
        self.http = ResilientHttpClient(
            provider="gmail_oauth",
            http_client=http_client,
            backoff_base=backoff_base,
        )

    def ensure_configured(self) -> None:
        if not settings.google_oauth_configured:
            raise IntegrationConfigError(
                "Google OAuth credentials are not configured. Set GOOGLE_CLIENT_ID and "
                "GOOGLE_CLIENT_SECRET in backend/.env."
            )

    def create_authorization_url(
        self,
        db: Session,
        *,
        redirect_uri: str | None = None,
    ) -> tuple[str, str]:
        """Generate a Google OAuth 2.0 consent URL with persisted CSRF state and PKCE."""
        self.ensure_configured()

        # Opportunistically purge expired OAuth states
        now = utcnow()
        db.query(OAuthState).filter(OAuthState.expires_at < now).delete()

        state = generate_oauth_state()
        code_verifier, code_challenge = generate_pkce_pair()
        effective_redirect = redirect_uri or settings.GOOGLE_GMAIL_REDIRECT_URI

        oauth_state = OAuthState(
            state=state,
            provider=self.provider,
            code_verifier=code_verifier,
            redirect_uri=effective_redirect,
            expires_at=now + timedelta(seconds=settings.OAUTH_STATE_TTL_SECONDS),
        )
        db.add(oauth_state)
        db.commit()

        params = {
            "client_id": settings.GOOGLE_CLIENT_ID,
            "redirect_uri": effective_redirect,
            "response_type": "code",
            "scope": " ".join(GMAIL_SCOPES),
            "access_type": "offline",
            "prompt": "consent",
            "include_granted_scopes": "true",
            "state": state,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }
        auth_url = f"{GOOGLE_AUTH_URL}?{urlencode(params)}"
        logger.info("Generated Gmail OAuth consent URL state_prefix=%s", state[:8])
        return auth_url, state

    def consume_state(self, db: Session, state: str | None) -> OAuthState:
        """Validate and consume a persisted OAuth state token (prevents CSRF & replay)."""
        if not state:
            raise OAuthStateError("Missing OAuth state parameter.")

        record = (
            db.query(OAuthState)
            .filter(OAuthState.state == state, OAuthState.provider == self.provider)
            .first()
        )
        if record is None:
            raise OAuthStateError("Invalid or already-used OAuth state. Please start connecting again.")

        expires_at = ensure_utc(record.expires_at)
        now = utcnow()
        db.delete(record)
        db.commit()

        if expires_at is not None and expires_at < now:
            raise OAuthStateError("OAuth login session expired. Please try connecting Gmail again.")

        return record

    def exchange_code(
        self,
        db: Session,
        *,
        code: str,
        state: str,
    ) -> dict[str, Any]:
        """Validate OAuth state and exchange authorization code for tokens."""
        self.ensure_configured()
        state_record = self.consume_state(db, state)
        redirect_uri = state_record.redirect_uri or settings.GOOGLE_GMAIL_REDIRECT_URI

        payload: dict[str, Any] = {
            "client_id": settings.GOOGLE_CLIENT_ID,
            "client_secret": settings.GOOGLE_CLIENT_SECRET,
            "code": code,
            "grant_type": "authorization_code",
            "redirect_uri": redirect_uri,
        }
        if state_record.code_verifier:
            payload["code_verifier"] = state_record.code_verifier

        resp = self.http.request("POST", GOOGLE_TOKEN_URL, data=payload)
        if resp.status_code != 200:
            detail = self._extract_google_error(resp)
            logger.warning("Gmail token exchange failed status=%d detail=%s", resp.status_code, detail)
            raise AuthenticationRequiredError(f"Gmail authorization failed: {detail}")

        token_data = resp.json()
        if "access_token" not in token_data:
            raise AuthenticationRequiredError("Google OAuth did not return an access token.")
        return token_data

    def store_tokens(
        self,
        db: Session,
        token_data: dict[str, Any],
        *,
        email_address: str | None = None,
        history_id: str | None = None,
    ) -> IntegrationConnection:
        """Encrypt and persist access/refresh tokens onto IntegrationConnection."""
        conn = ensure_integration_connection(db, self.provider, platform="gmail")

        access_token = token_data.get("access_token")
        refresh_token = token_data.get("refresh_token")
        expires_in = int(token_data.get("expires_in", 3600))
        scope_str = str(token_data.get("scope", " ".join(GMAIL_SCOPES)))
        scopes = [s for s in scope_str.split() if s]

        conn.encrypted_access_token = encrypt_secret(access_token)
        # Keep previous refresh token if Google omits it during re-authorization
        if refresh_token:
            conn.encrypted_refresh_token = encrypt_secret(refresh_token)
        conn.token_type = token_data.get("token_type", "Bearer")
        conn.token_expires_at = utcnow() + timedelta(seconds=expires_in)
        conn.scopes = scopes or list(GMAIL_SCOPES)
        conn.status = IntegrationStatus.CONNECTED.value
        conn.last_error = None
        if email_address:
            conn.external_account_id = email_address
            conn.external_account_name = email_address
            if conn.source_account is not None:
                conn.source_account.account_handle = email_address
        if history_id and not conn.sync_cursor:
            conn.config_metadata = {**(conn.config_metadata or {}), "initial_history_id": str(history_id)}
        if conn.source_account is not None:
            conn.source_account.status = IntegrationStatus.CONNECTED.value
        conn.updated_at = utcnow()

        db.commit()
        db.refresh(conn)
        return conn

    def get_valid_access_token(
        self,
        db: Session,
        conn: IntegrationConnection,
        *,
        force_refresh: bool = False,
    ) -> str:
        """Return a valid decrypted access token, refreshing automatically when expired."""
        if not conn.encrypted_access_token and not conn.encrypted_refresh_token:
            self._mark_auth_required(db, conn, "Gmail account is not connected. Please connect Gmail.")
            raise AuthenticationRequiredError("Gmail account is not connected. Please connect Gmail.")

        try:
            access_token = decrypt_secret(conn.encrypted_access_token)
        except ValueError as exc:
            self._mark_auth_required(db, conn, str(exc))
            raise AuthenticationRequiredError(str(exc)) from exc

        expires_at = ensure_utc(conn.token_expires_at)
        needs_refresh = force_refresh or not access_token
        if expires_at is not None and expires_at <= utcnow() + timedelta(seconds=60):
            needs_refresh = True

        if not needs_refresh and access_token:
            return access_token

        return self.refresh_access_token(db, conn)

    def refresh_access_token(self, db: Session, conn: IntegrationConnection) -> str:
        """Refresh the Gmail OAuth access token using the encrypted refresh token."""
        self.ensure_configured()
        try:
            refresh_token = decrypt_secret(conn.encrypted_refresh_token)
        except ValueError as exc:
            self._mark_auth_required(db, conn, str(exc))
            raise AuthenticationRequiredError(str(exc)) from exc

        if not refresh_token:
            msg = "Gmail access expired and no refresh token is available. Please reconnect Gmail."
            self._mark_auth_required(db, conn, msg)
            raise AuthenticationRequiredError(msg)

        resp = self.http.request(
            "POST",
            GOOGLE_TOKEN_URL,
            data={
                "client_id": settings.GOOGLE_CLIENT_ID,
                "client_secret": settings.GOOGLE_CLIENT_SECRET,
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            },
        )
        if resp.status_code in (400, 401):
            detail = self._extract_google_error(resp)
            msg = f"Gmail permissions expired or were revoked ({detail}). Please reconnect Gmail."
            logger.warning("Gmail token refresh rejected status=%d detail=%s", resp.status_code, detail)
            self._mark_auth_required(db, conn, msg)
            raise AuthenticationRequiredError(msg)
        if resp.status_code != 200:
            detail = self._extract_google_error(resp)
            raise ExternalAPIError(f"Failed to refresh Gmail token: {detail}", status_code=502)

        data = resp.json()
        new_access = data.get("access_token")
        if not new_access:
            raise ExternalAPIError("Google token refresh response missing access_token.")

        expires_in = int(data.get("expires_in", 3600))
        conn.encrypted_access_token = encrypt_secret(new_access)
        if data.get("refresh_token"):
            conn.encrypted_refresh_token = encrypt_secret(data["refresh_token"])
        conn.token_expires_at = utcnow() + timedelta(seconds=expires_in)
        conn.last_error = None
        conn.updated_at = utcnow()
        db.commit()
        logger.info("Refreshed Gmail OAuth access token account=%s", conn.external_account_id)
        return new_access

    def revoke_and_clear(self, db: Session, conn: IntegrationConnection) -> None:
        """Best-effort revoke OAuth token at Google and wipe stored credentials."""
        token_to_revoke: str | None = None
        try:
            token_to_revoke = decrypt_secret(conn.encrypted_refresh_token) or decrypt_secret(
                conn.encrypted_access_token
            )
        except ValueError:
            token_to_revoke = None

        if token_to_revoke:
            try:
                self.http.request("POST", GOOGLE_REVOKE_URL, params={"token": token_to_revoke})
            except Exception:
                logger.info("Best-effort Gmail token revoke did not complete; clearing locally.")

        conn.encrypted_access_token = None
        conn.encrypted_refresh_token = None
        conn.token_type = None
        conn.token_expires_at = None
        conn.scopes = []
        conn.sync_cursor = None
        conn.external_account_id = None
        conn.external_account_name = None
        conn.status = IntegrationStatus.NOT_CONNECTED.value
        conn.last_error = None
        conn.updated_at = utcnow()
        if conn.source_account is not None:
            conn.source_account.status = IntegrationStatus.NOT_CONNECTED.value
            conn.source_account.account_handle = "Not connected"
        db.commit()

    @staticmethod
    def _mark_auth_required(db: Session, conn: IntegrationConnection, message: str) -> None:
        conn.status = IntegrationStatus.AUTH_REQUIRED.value
        conn.last_error = message
        conn.updated_at = utcnow()
        if conn.source_account is not None:
            conn.source_account.status = IntegrationStatus.AUTH_REQUIRED.value
        db.commit()

    @staticmethod
    def _extract_google_error(response: httpx.Response) -> str:
        try:
            body = response.json()
            if isinstance(body, dict):
                return str(
                    body.get("error_description")
                    or (body.get("error", {}).get("message") if isinstance(body.get("error"), dict) else None)
                    or body.get("error")
                    or f"HTTP {response.status_code}"
                )
        except Exception:
            pass
        return f"HTTP {response.status_code}"
