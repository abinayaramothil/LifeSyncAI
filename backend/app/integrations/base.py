"""Common integration abstractions, error hierarchy, retry HTTP client, and DB helpers."""

from __future__ import annotations

import logging
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.config import settings
from app.models import IntegrationConnection, SourceAccount, SyncRun, utcnow

logger = logging.getLogger("lifesync.integrations")


class IntegrationStatus(str, Enum):
    CONNECTED = "connected"
    NOT_CONNECTED = "not_connected"
    SYNCING = "syncing"
    AUTH_REQUIRED = "auth_required"
    SYNC_FAILED = "sync_failed"


class IntegrationError(Exception):
    """Base user-facing integration error."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 500,
        requires_reauth: bool = False,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.requires_reauth = requires_reauth


class IntegrationConfigError(IntegrationError):
    """Raised when required environment variables or credentials are not configured."""

    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=400, requires_reauth=False)


class AuthenticationRequiredError(IntegrationError):
    """Raised when OAuth tokens are missing, expired beyond refresh, or revoked."""

    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=401, requires_reauth=True)


class OAuthStateError(IntegrationError):
    """Raised when OAuth state parameter is invalid, missing, or expired."""

    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=400, requires_reauth=False)


class ExternalAPIError(IntegrationError):
    """Raised when an upstream provider API fails, times out, or exceeds rate limits."""

    def __init__(self, message: str, *, status_code: int = 502) -> None:
        super().__init__(message, status_code=status_code, requires_reauth=False)


@dataclass
class SyncResult:
    provider: str
    status: str
    items_fetched: int = 0
    items_created: int = 0
    items_updated: int = 0
    items_skipped: int = 0
    cursor_before: str | None = None
    cursor_after: str | None = None
    synced_at: datetime = field(default_factory=utcnow)
    message: str = ""
    sync_run_id: str | None = None


DEFAULT_SOURCE_META: dict[str, tuple[str, str]] = {
    "gmail": ("Gmail", "Not connected"),
    "whatsapp": ("WhatsApp", "WhatsApp Business Cloud API"),
    "calendar": ("Calendar", "Not connected"),
    "telegram": ("Telegram", "@lifesync_dev_bot"),
    "notes": ("Notes", "Local Personal Vault"),
}


def make_snippet(text: str, max_len: int = 120) -> str:
    compact = " ".join((text or "").strip().split())
    if not compact:
        return ""
    return compact if len(compact) <= max_len else compact[: max_len - 1].rstrip() + "…"


def ensure_utc(dt: datetime | None) -> datetime | None:
    """Normalize SQLite naive datetimes to UTC-aware datetimes."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def ensure_default_sources(db: Session) -> dict[str, SourceAccount]:
    """Ensure all core platform SourceAccount rows exist without wiping Stage 1 data."""
    existing = {s.platform: s for s in db.query(SourceAccount).all()}
    created_any = False
    for platform, (display_name, handle) in DEFAULT_SOURCE_META.items():
        if platform not in existing:
            default_status = "connected" if platform == "notes" else "not_connected"
            src = SourceAccount(
                platform=platform,
                display_name=display_name,
                account_handle=handle,
                status=default_status,
                last_synced_at=utcnow() if platform == "notes" else None,
            )
            db.add(src)
            existing[platform] = src
            created_any = True
    if created_any:
        db.commit()
    return existing


def ensure_source_account(db: Session, platform: str) -> SourceAccount:
    src = db.query(SourceAccount).filter(SourceAccount.platform == platform).first()
    if src is None:
        display_name, handle = DEFAULT_SOURCE_META.get(platform, (platform.title(), "Not connected"))
        src = SourceAccount(
            platform=platform,
            display_name=display_name,
            account_handle=handle,
            status="connected" if platform == "notes" else "not_connected",
        )
        db.add(src)
        db.flush()
    return src


def ensure_integration_connection(db: Session, provider: str, platform: str | None = None) -> IntegrationConnection:
    """Return or create the persistent IntegrationConnection for a provider."""
    conn = (
        db.query(IntegrationConnection)
        .filter(IntegrationConnection.provider == provider)
        .first()
    )
    if conn is not None:
        return conn

    source = ensure_source_account(db, platform or provider)
    default_status = (
        IntegrationStatus.CONNECTED.value
        if provider == "notes"
        else IntegrationStatus.NOT_CONNECTED.value
    )
    conn = IntegrationConnection(
        source_account_id=source.id,
        provider=provider,
        status=default_status,
        external_account_id="local_vault" if provider == "notes" else None,
        external_account_name="Local Personal Vault" if provider == "notes" else None,
        scopes=[],
        config_metadata={},
        last_synced_at=utcnow() if provider == "notes" else None,
    )
    db.add(conn)
    db.flush()
    return conn


def start_sync_run(
    db: Session,
    connection: IntegrationConnection,
    *,
    trigger: str = "manual",
) -> SyncRun:
    run = SyncRun(
        connection_id=connection.id,
        provider=connection.provider,
        trigger=trigger,
        status="running",
        cursor_before=connection.sync_cursor,
        started_at=utcnow(),
    )
    connection.status = IntegrationStatus.SYNCING.value
    connection.last_error = None
    if connection.source_account is not None:
        connection.source_account.status = IntegrationStatus.SYNCING.value
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def finish_sync_run(
    db: Session,
    connection: IntegrationConnection,
    run: SyncRun,
    result: SyncResult,
) -> SyncRun:
    now = utcnow()
    run.status = "success"
    run.items_fetched = result.items_fetched
    run.items_created = result.items_created
    run.items_updated = result.items_updated
    run.items_skipped = result.items_skipped
    run.cursor_after = result.cursor_after
    run.completed_at = now

    connection.status = IntegrationStatus.CONNECTED.value
    connection.sync_cursor = result.cursor_after or connection.sync_cursor
    connection.last_synced_at = now
    connection.last_error = None
    connection.updated_at = now
    if connection.source_account is not None:
        connection.source_account.status = IntegrationStatus.CONNECTED.value
        connection.source_account.last_synced_at = now

    db.commit()
    db.refresh(run)
    result.sync_run_id = run.id
    result.synced_at = now
    return run


def fail_sync_run(
    db: Session,
    connection: IntegrationConnection,
    run: SyncRun,
    error_message: str,
    *,
    requires_reauth: bool = False,
) -> SyncRun:
    now = utcnow()
    next_status = (
        IntegrationStatus.AUTH_REQUIRED.value
        if requires_reauth
        else IntegrationStatus.SYNC_FAILED.value
    )
    run.status = "failed"
    run.error_message = error_message
    run.completed_at = now

    connection.status = next_status
    connection.last_error = error_message
    connection.updated_at = now
    if connection.source_account is not None:
        connection.source_account.status = next_status

    db.commit()
    db.refresh(run)
    return run


class ResilientHttpClient:
    """HTTP client wrapper with timeouts, exponential backoff retries, and safe logging."""

    RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}

    def __init__(
        self,
        *,
        provider: str,
        http_client: httpx.Client | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
        backoff_base: float = 0.5,
    ) -> None:
        self.provider = provider
        self._external_client = http_client
        self.timeout = timeout or settings.EXTERNAL_HTTP_TIMEOUT_SECONDS
        self.max_retries = (
            max_retries if max_retries is not None else settings.EXTERNAL_HTTP_MAX_RETRIES
        )
        self.backoff_base = backoff_base

    def request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
        data: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> httpx.Response:
        client = self._external_client
        close_after = False
        if client is None:
            client = httpx.Client(timeout=httpx.Timeout(self.timeout))
            close_after = True

        last_exc: Exception | None = None
        try:
            for attempt in range(self.max_retries + 1):
                try:
                    response = client.request(
                        method,
                        url,
                        headers=headers,
                        params=params,
                        data=data,
                        json=json_body,
                    )
                except httpx.TimeoutException as exc:
                    last_exc = exc
                    logger.warning(
                        "HTTP timeout provider=%s method=%s url=%s attempt=%d",
                        self.provider,
                        method,
                        url,
                        attempt + 1,
                    )
                    if attempt < self.max_retries:
                        self._sleep_backoff(attempt)
                        continue
                    raise ExternalAPIError(
                        f"{self.provider.title()} API request timed out. Please try again.",
                        status_code=504,
                    ) from exc
                except httpx.TransportError as exc:
                    last_exc = exc
                    logger.warning(
                        "HTTP transport error provider=%s method=%s url=%s attempt=%d err=%s",
                        self.provider,
                        method,
                        url,
                        attempt + 1,
                        exc.__class__.__name__,
                    )
                    if attempt < self.max_retries:
                        self._sleep_backoff(attempt)
                        continue
                    raise ExternalAPIError(
                        f"Could not reach {self.provider.title()} API. Check network connectivity.",
                        status_code=502,
                    ) from exc

                if response.status_code in self.RETRYABLE_STATUS_CODES and attempt < self.max_retries:
                    retry_after = self._parse_retry_after(response.headers.get("Retry-After"))
                    logger.warning(
                        "Retryable HTTP status provider=%s status=%d url=%s attempt=%d",
                        self.provider,
                        response.status_code,
                        url,
                        attempt + 1,
                    )
                    self._sleep_backoff(attempt, retry_after=retry_after)
                    continue

                return response

            raise ExternalAPIError(
                f"{self.provider.title()} API failed after retries.",
                status_code=502,
            ) from last_exc
        finally:
            if close_after:
                client.close()

    def _sleep_backoff(self, attempt: int, retry_after: float | None = None) -> None:
        if self.backoff_base <= 0:
            return
        delay = retry_after if retry_after is not None else self.backoff_base * (2**attempt)
        time.sleep(min(delay, 10.0))

    @staticmethod
    def _parse_retry_after(header_value: str | None) -> float | None:
        if not header_value:
            return None
        try:
            return max(0.0, float(header_value))
        except ValueError:
            return None


class BaseIntegration(ABC):
    """Common contract implemented by Stage 2 external source integrations."""

    provider: str
    platform: str

    @abstractmethod
    def get_status(self, db: Session) -> dict[str, Any]:
        """Return structured connection and configuration status."""

    @abstractmethod
    def sync(self, db: Session, *, trigger: str = "manual") -> SyncResult:
        """Synchronize data from the source into the unified inbox database."""

    @abstractmethod
    def disconnect(self, db: Session) -> dict[str, Any]:
        """Disconnect and revoke/clear stored credentials where applicable."""
