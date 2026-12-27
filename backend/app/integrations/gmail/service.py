"""Gmail integration service orchestrating OAuth, incremental sync, and DB persistence."""

from __future__ import annotations

import logging
from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.config import settings
from app.integrations.base import (
    AuthenticationRequiredError,
    BaseIntegration,
    IntegrationError,
    IntegrationStatus,
    SyncResult,
    ensure_integration_connection,
    ensure_utc,
    fail_sync_run,
    finish_sync_run,
    make_snippet,
    start_sync_run,
)
from app.integrations.gmail.auth import GMAIL_SCOPES, GmailOAuthManager
from app.integrations.gmail.client import GmailClient, GmailHistoryExpiredError
from app.integrations.gmail.mapper import (
    build_message_metadata,
    merge_participants,
    parse_gmail_message,
)
from app.models import Conversation, IntegrationConnection, Message, utcnow

logger = logging.getLogger("lifesync.integrations.gmail.service")


class GmailIntegrationService(BaseIntegration):
    """End-to-end Gmail OAuth & synchronization service."""

    provider = "gmail"
    platform = "gmail"

    def __init__(
        self,
        *,
        http_client: httpx.Client | None = None,
        backoff_base: float = 0.5,
    ) -> None:
        self.auth = GmailOAuthManager(http_client=http_client, backoff_base=backoff_base)
        self.client = GmailClient(http_client=http_client, backoff_base=backoff_base)

    def get_status(self, db: Session) -> dict[str, Any]:
        conn = ensure_integration_connection(db, self.provider, platform=self.platform)
        db.commit()
        return {
            "provider": self.provider,
            "platform": self.platform,
            "display_name": "Gmail",
            "status": conn.status,
            "is_configured": settings.google_oauth_configured,
            "supports_oauth": True,
            "supports_sync": True,
            "account_email": conn.external_account_id,
            "account_name": conn.external_account_name,
            "scopes": conn.scopes or [],
            "last_synced_at": conn.last_synced_at,
            "last_error": conn.last_error,
            "has_cursor": bool(conn.sync_cursor),
            "config_hint": (
                None
                if settings.google_oauth_configured
                else "Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in backend/.env to connect Gmail."
            ),
        }

    def start_oauth(self, db: Session, *, redirect_uri: str | None = None) -> dict[str, Any]:
        auth_url, state = self.auth.create_authorization_url(db, redirect_uri=redirect_uri)
        return {
            "provider": self.provider,
            "auth_url": auth_url,
            "state": state,
            "scopes": list(GMAIL_SCOPES),
        }

    def complete_oauth(self, db: Session, *, code: str, state: str) -> IntegrationConnection:
        token_data = self.auth.exchange_code(db, code=code, state=state)
        access_token = token_data["access_token"]

        profile = self.client.get_profile(access_token)
        email_address = str(profile.get("emailAddress") or "")
        history_id = str(profile["historyId"]) if profile.get("historyId") else None

        conn = self.auth.store_tokens(
            db,
            token_data,
            email_address=email_address or None,
            history_id=history_id,
        )
        logger.info("Connected Gmail account email=%s", email_address)
        return conn

    def disconnect(self, db: Session) -> dict[str, Any]:
        conn = ensure_integration_connection(db, self.provider, platform=self.platform)
        self.auth.revoke_and_clear(db, conn)
        logger.info("Disconnected Gmail integration")
        return self.get_status(db)

    def sync(
        self,
        db: Session,
        *,
        trigger: str = "manual",
        max_messages: int | None = None,
    ) -> SyncResult:
        conn = ensure_integration_connection(db, self.provider, platform=self.platform)
        if conn.status == IntegrationStatus.NOT_CONNECTED.value and not conn.encrypted_access_token:
            raise AuthenticationRequiredError("Gmail is not connected. Connect your Gmail account first.")

        limit = max_messages or settings.GMAIL_SYNC_MAX_MESSAGES
        run = start_sync_run(db, conn, trigger=trigger)
        cursor_before = conn.sync_cursor

        try:
            access_token = self.auth.get_valid_access_token(db, conn)
            result = self._execute_sync(db, conn, access_token, limit=limit)
            result.cursor_before = cursor_before
            finish_sync_run(db, conn, run, result)
            logger.info(
                "Gmail sync completed fetched=%d created=%d skipped=%d cursor=%s",
                result.items_fetched,
                result.items_created,
                result.items_skipped,
                result.cursor_after,
            )
            return result
        except AuthenticationRequiredError as exc:
            # Retry once with forced refresh if the initial token became invalid mid-flight
            if conn.encrypted_refresh_token and "revoked" not in exc.message.lower():
                try:
                    refreshed = self.auth.get_valid_access_token(db, conn, force_refresh=True)
                    result = self._execute_sync(db, conn, refreshed, limit=limit)
                    result.cursor_before = cursor_before
                    finish_sync_run(db, conn, run, result)
                    return result
                except AuthenticationRequiredError as retry_exc:
                    fail_sync_run(db, conn, run, retry_exc.message, requires_reauth=True)
                    raise retry_exc
            fail_sync_run(db, conn, run, exc.message, requires_reauth=True)
            raise
        except IntegrationError as exc:
            fail_sync_run(db, conn, run, exc.message, requires_reauth=exc.requires_reauth)
            raise
        except Exception as exc:
            logger.exception("Unexpected Gmail sync error")
            msg = f"Unexpected Gmail sync error: {exc}"
            fail_sync_run(db, conn, run, msg, requires_reauth=False)
            raise IntegrationError(msg) from exc

    def _execute_sync(
        self,
        db: Session,
        conn: IntegrationConnection,
        access_token: str,
        *,
        limit: int,
    ) -> SyncResult:
        stubs: list[dict[str, str]]
        new_cursor: str | None = conn.sync_cursor

        if conn.sync_cursor:
            try:
                stubs, hist_cursor = self.client.list_history_paginated(
                    access_token,
                    start_history_id=conn.sync_cursor,
                    max_total=limit,
                )
                if hist_cursor:
                    new_cursor = hist_cursor
            except GmailHistoryExpiredError:
                logger.info("Gmail historyId expired; falling back to paginated list sync.")
                stubs = self.client.list_messages_paginated(access_token, max_total=limit)
                profile = self.client.get_profile(access_token)
                if profile.get("historyId"):
                    new_cursor = str(profile["historyId"])
        else:
            stubs = self.client.list_messages_paginated(access_token, max_total=limit)
            profile = self.client.get_profile(access_token)
            if profile.get("emailAddress") and not conn.external_account_id:
                conn.external_account_id = str(profile["emailAddress"])
                conn.external_account_name = str(profile["emailAddress"])
                if conn.source_account is not None:
                    conn.source_account.account_handle = str(profile["emailAddress"])
            if profile.get("historyId"):
                new_cursor = str(profile["historyId"])

        # Pre-check existing Gmail external_message_ids to avoid unnecessary API calls & duplicates
        existing_msg_ids = {
            row[0]
            for row in db.query(Message.external_message_id)
            .join(Conversation, Conversation.id == Message.conversation_id)
            .filter(
                Conversation.source_account_id == conn.source_account_id,
                Message.external_message_id.isnot(None),
            )
            .all()
        }

        fetched = len(stubs)
        created = 0
        skipped = 0
        highest_history_int = int(new_cursor) if (new_cursor and new_cursor.isdigit()) else 0

        for stub in stubs:
            ext_msg_id = str(stub.get("id") or "")
            if not ext_msg_id:
                continue
            if ext_msg_id in existing_msg_ids:
                skipped += 1
                continue

            raw_message = self.client.get_message(access_token, ext_msg_id)
            parsed = parse_gmail_message(raw_message, account_email=conn.external_account_id)
            if parsed.history_id and parsed.history_id.isdigit():
                highest_history_int = max(highest_history_int, int(parsed.history_id))

            inserted = self._upsert_email(db, conn, parsed)
            if inserted:
                created += 1
                existing_msg_ids.add(parsed.external_message_id)
            else:
                skipped += 1

        if highest_history_int > 0:
            new_cursor = str(highest_history_int)

        db.commit()
        return SyncResult(
            provider=self.provider,
            status="success",
            items_fetched=fetched,
            items_created=created,
            items_updated=0,
            items_skipped=skipped,
            cursor_after=new_cursor,
            message=f"Synced Gmail: {created} new email(s), {skipped} already present.",
        )

    def _upsert_email(
        self,
        db: Session,
        conn: IntegrationConnection,
        parsed,
    ) -> bool:
        """Map a ParsedGmailMessage into Conversation + Message without duplicates."""
        conv = (
            db.query(Conversation)
            .filter(
                Conversation.source_account_id == conn.source_account_id,
                Conversation.external_thread_id == parsed.external_thread_id,
            )
            .first()
        )

        if conv is None:
            conv = Conversation(
                source_account_id=conn.source_account_id,
                external_thread_id=parsed.external_thread_id,
                title=parsed.subject,
                subtitle=f"{parsed.sender_name} <{parsed.sender_handle}>",
                snippet=make_snippet(parsed.snippet or parsed.body),
                conversation_type="email",
                participants=merge_participants([], parsed, conn.external_account_id),
                extra_metadata={
                    "origin": "gmail_api",
                    "source_channel": "Gmail",
                    "gmail_thread_id": parsed.external_thread_id,
                    "has_attachments": bool(parsed.attachments),
                    "label_ids": parsed.label_ids,
                },
                unread_count=0 if (parsed.is_read or parsed.direction == "outbound") else 1,
                is_pinned=False,
                is_starred=parsed.is_starred,
                is_archived="INBOX" not in parsed.label_ids and "SENT" not in parsed.label_ids,
                last_message_at=parsed.sent_at,
                created_at=parsed.sent_at,
                updated_at=parsed.sent_at,
            )
            db.add(conv)
            db.flush()
        else:
            existing_msg = (
                db.query(Message)
                .filter(
                    Message.conversation_id == conv.id,
                    Message.external_message_id == parsed.external_message_id,
                )
                .first()
            )
            if existing_msg is not None:
                return False

            conv.participants = merge_participants(
                conv.participants,
                parsed,
                conn.external_account_id,
            )
            current_last = ensure_utc(conv.last_message_at)
            if current_last is None or parsed.sent_at >= current_last:
                conv.last_message_at = parsed.sent_at
                conv.snippet = make_snippet(parsed.snippet or parsed.body)
                conv.subtitle = f"{parsed.sender_name} <{parsed.sender_handle}>"
            if not parsed.is_read and parsed.direction == "inbound":
                conv.unread_count = (conv.unread_count or 0) + 1
            if parsed.is_starred:
                conv.is_starred = True
            meta = dict(conv.extra_metadata or {})
            if parsed.attachments:
                meta["has_attachments"] = True
            meta["gmail_thread_id"] = parsed.external_thread_id
            meta["origin"] = "gmail_api"
            conv.extra_metadata = meta
            conv.updated_at = utcnow()

        msg = Message(
            conversation_id=conv.id,
            external_message_id=parsed.external_message_id,
            sender_name=parsed.sender_name,
            sender_handle=parsed.sender_handle,
            direction=parsed.direction,
            subject=parsed.subject,
            body=parsed.body,
            extra_metadata=build_message_metadata(parsed),
            is_read=parsed.is_read,
            sent_at=parsed.sent_at,
            created_at=utcnow(),
        )
        db.add(msg)
        db.flush()
        return True
