"""Google Calendar integration service orchestrating OAuth, incremental sync, and DB updates."""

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
    fail_sync_run,
    finish_sync_run,
    make_snippet,
    start_sync_run,
)
from app.integrations.google_calendar.auth import (
    CALENDAR_SCOPES,
    GoogleCalendarOAuthManager,
)
from app.integrations.google_calendar.client import (
    CalendarSyncTokenExpiredError,
    GoogleCalendarClient,
)
from app.integrations.google_calendar.mapper import (
    build_event_conversation_metadata,
    build_event_message_payload,
    build_event_participants,
    parse_calendar_event,
)
from app.models import Conversation, IntegrationConnection, Message, utcnow

logger = logging.getLogger("lifesync.integrations.calendar.service")


class GoogleCalendarIntegrationService(BaseIntegration):
    """End-to-end Google Calendar OAuth & incremental synchronization service."""

    provider = "calendar"
    platform = "calendar"

    def __init__(
        self,
        *,
        http_client: httpx.Client | None = None,
        backoff_base: float = 0.5,
    ) -> None:
        self.auth = GoogleCalendarOAuthManager(http_client=http_client, backoff_base=backoff_base)
        self.client = GoogleCalendarClient(http_client=http_client, backoff_base=backoff_base)

    def get_status(self, db: Session) -> dict[str, Any]:
        conn = ensure_integration_connection(db, self.provider, platform=self.platform)
        db.commit()
        return {
            "provider": self.provider,
            "platform": self.platform,
            "display_name": "Google Calendar",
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
                else "Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in backend/.env to connect Google Calendar."
            ),
        }

    def start_oauth(self, db: Session, *, redirect_uri: str | None = None) -> dict[str, Any]:
        auth_url, state = self.auth.create_authorization_url(db, redirect_uri=redirect_uri)
        return {
            "provider": self.provider,
            "auth_url": auth_url,
            "state": state,
            "scopes": list(CALENDAR_SCOPES),
        }

    def complete_oauth(self, db: Session, *, code: str, state: str) -> IntegrationConnection:
        token_data = self.auth.exchange_code(db, code=code, state=state)
        access_token = token_data["access_token"]

        cal_meta = self.client.get_primary_calendar(access_token)
        cal_id = str(cal_meta.get("id") or "primary")
        cal_name = str(cal_meta.get("summary") or cal_id)
        time_zone = str(cal_meta.get("timeZone") or "") or None

        conn = self.auth.store_tokens(
            db,
            token_data,
            calendar_id=cal_id,
            calendar_name=cal_name,
            time_zone=time_zone,
        )
        logger.info("Connected Google Calendar account=%s", cal_id)
        return conn

    def disconnect(self, db: Session) -> dict[str, Any]:
        conn = ensure_integration_connection(db, self.provider, platform=self.platform)
        self.auth.revoke_and_clear(db, conn)
        logger.info("Disconnected Google Calendar integration")
        return self.get_status(db)

    def sync(
        self,
        db: Session,
        *,
        trigger: str = "manual",
        max_events: int | None = None,
    ) -> SyncResult:
        conn = ensure_integration_connection(db, self.provider, platform=self.platform)
        if conn.status == IntegrationStatus.NOT_CONNECTED.value and not conn.encrypted_access_token:
            raise AuthenticationRequiredError(
                "Google Calendar is not connected. Connect your Google Calendar first."
            )

        limit = max_events or settings.CALENDAR_SYNC_MAX_EVENTS
        run = start_sync_run(db, conn, trigger=trigger)
        cursor_before = conn.sync_cursor

        try:
            access_token = self.auth.get_valid_access_token(db, conn)
            result = self._execute_sync(db, conn, access_token, limit=limit)
            result.cursor_before = cursor_before
            finish_sync_run(db, conn, run, result)
            logger.info(
                "Calendar sync completed fetched=%d created=%d updated=%d skipped=%d",
                result.items_fetched,
                result.items_created,
                result.items_updated,
                result.items_skipped,
            )
            return result
        except AuthenticationRequiredError as exc:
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
            logger.exception("Unexpected Calendar sync error")
            msg = f"Unexpected Google Calendar sync error: {exc}"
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
        try:
            raw_events, next_sync_token = self.client.list_events_paginated(
                access_token,
                sync_token=conn.sync_cursor,
                max_total=limit,
            )
        except CalendarSyncTokenExpiredError:
            logger.info("Google Calendar syncToken expired (410); running full resync.")
            raw_events, next_sync_token = self.client.list_events_paginated(
                access_token,
                sync_token=None,
                max_total=limit,
            )

        created = 0
        updated = 0
        skipped = 0

        for raw_event in raw_events:
            event_id = str(raw_event.get("id") or "")
            if not event_id:
                skipped += 1
                continue
            parsed = parse_calendar_event(raw_event)
            outcome = self._upsert_event(db, conn, parsed)
            if outcome == "created":
                created += 1
            elif outcome == "updated":
                updated += 1
            else:
                skipped += 1

        db.commit()
        return SyncResult(
            provider=self.provider,
            status="success",
            items_fetched=len(raw_events),
            items_created=created,
            items_updated=updated,
            items_skipped=skipped,
            cursor_after=next_sync_token or conn.sync_cursor,
            message=(
                f"Synced Google Calendar: {created} new, {updated} updated, "
                f"{skipped} unchanged."
            ),
        )

    def _upsert_event(
        self,
        db: Session,
        conn: IntegrationConnection,
        parsed,
    ) -> str:
        """Create, update, or mark cancelled a calendar event conversation without duplicates."""
        conv = (
            db.query(Conversation)
            .filter(
                Conversation.source_account_id == conn.source_account_id,
                Conversation.external_thread_id == parsed.external_event_id,
            )
            .first()
        )

        # Ignore cancelled/deleted events that were never imported
        if conv is None and parsed.is_cancelled:
            return "skipped"

        subtitle, body, msg_metadata = build_event_message_payload(parsed)
        conv_metadata = build_event_conversation_metadata(parsed)
        participants = build_event_participants(parsed)
        event_timestamp = parsed.start_dt or parsed.updated_at

        if conv is None:
            conv = Conversation(
                source_account_id=conn.source_account_id,
                external_thread_id=parsed.external_event_id,
                title=parsed.title,
                subtitle=subtitle,
                snippet=make_snippet(body),
                conversation_type="event",
                participants=participants,
                extra_metadata=conv_metadata,
                unread_count=1,
                is_pinned=False,
                is_starred=False,
                is_archived=False,
                last_message_at=event_timestamp,
                created_at=parsed.updated_at,
                updated_at=parsed.updated_at,
            )
            db.add(conv)
            db.flush()

            msg = Message(
                conversation_id=conv.id,
                external_message_id=parsed.external_event_id,
                sender_name="Google Calendar",
                sender_handle=parsed.organizer_email,
                direction="system",
                subject=parsed.title,
                body=body,
                extra_metadata=msg_metadata,
                is_read=False,
                sent_at=event_timestamp,
                created_at=utcnow(),
            )
            db.add(msg)
            db.flush()
            return "created"

        # Existing event: check etag / cancellation / field changes
        existing_meta = dict(conv.extra_metadata or {})
        existing_etag = existing_meta.get("etag")
        if (
            existing_etag
            and parsed.etag
            and existing_etag == parsed.etag
            and existing_meta.get("event_status") == parsed.status
        ):
            return "skipped"

        if parsed.is_cancelled:
            # Preserve existing title/metadata when Google returns minimal cancelled stub
            existing_meta["event_status"] = "cancelled"
            existing_meta["is_cancelled"] = True
            if parsed.etag:
                existing_meta["etag"] = parsed.etag
            conv.extra_metadata = existing_meta
            if not conv.subtitle or not conv.subtitle.startswith("Cancelled"):
                conv.subtitle = f"Cancelled · {conv.subtitle or 'Calendar Event'}"
            conv.snippet = make_snippet(f"[Cancelled] {conv.title}")
            conv.updated_at = utcnow()

            msg = (
                db.query(Message)
                .filter(
                    Message.conversation_id == conv.id,
                    Message.external_message_id == parsed.external_event_id,
                )
                .first()
            )
            if msg is not None:
                m_meta = dict(msg.extra_metadata or {})
                m_meta["event_status"] = "cancelled"
                card = dict(m_meta.get("event_card") or {})
                card["status"] = "Cancelled"
                m_meta["event_card"] = card
                msg.extra_metadata = m_meta
                if "[Cancelled]" not in msg.body:
                    msg.body = f"[Cancelled]\n{msg.body}"
            db.flush()
            return "updated"

        # Update existing event fields & primary message in place
        conv.title = parsed.title
        conv.subtitle = subtitle
        conv.snippet = make_snippet(body)
        conv.participants = participants
        conv.extra_metadata = conv_metadata
        conv.last_message_at = event_timestamp
        conv.updated_at = utcnow()

        msg = (
            db.query(Message)
            .filter(
                Message.conversation_id == conv.id,
                Message.external_message_id == parsed.external_event_id,
            )
            .first()
        )
        if msg is not None:
            msg.subject = parsed.title
            msg.body = body
            msg.sender_handle = parsed.organizer_email
            msg.extra_metadata = msg_metadata
            msg.sent_at = event_timestamp
        else:
            db.add(
                Message(
                    conversation_id=conv.id,
                    external_message_id=parsed.external_event_id,
                    sender_name="Google Calendar",
                    sender_handle=parsed.organizer_email,
                    direction="system",
                    subject=parsed.title,
                    body=body,
                    extra_metadata=msg_metadata,
                    is_read=False,
                    sent_at=event_timestamp,
                    created_at=utcnow(),
                )
            )
        db.flush()
        return "updated"
