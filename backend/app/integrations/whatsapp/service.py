"""WhatsApp Business Cloud API integration service."""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.orm import Session

from app.config import settings
from app.integrations.base import (
    IntegrationStatus,
    ensure_integration_connection,
    ensure_source_account,
    ensure_utc,
    make_snippet,
)
from app.integrations.whatsapp.mapper import (
    ParsedWhatsAppMessage,
    extract_incoming_whatsapp_messages,
)
from app.models import Conversation, Message, WebhookEvent, utcnow
from app.security import hash_payload

logger = logging.getLogger("lifesync.integrations.whatsapp.service")


class WhatsAppIntegrationService:
    """Handles truthful configuration status and incoming WhatsApp Business webhook persistence."""

    provider = "whatsapp"
    platform = "whatsapp"

    def get_status(self, db: Session) -> dict[str, Any]:
        conn = ensure_integration_connection(db, self.provider, platform=self.platform)
        source = ensure_source_account(db, self.platform)

        missing_vars: list[str] = []
        if not settings.WHATSAPP_VERIFY_TOKEN:
            missing_vars.append("WHATSAPP_VERIFY_TOKEN")
        if not settings.WHATSAPP_ACCESS_TOKEN:
            missing_vars.append("WHATSAPP_ACCESS_TOKEN")
        if not settings.WHATSAPP_PHONE_NUMBER_ID:
            missing_vars.append("WHATSAPP_PHONE_NUMBER_ID")
        if not settings.WHATSAPP_APP_SECRET:
            missing_vars.append("WHATSAPP_APP_SECRET")

        is_fully_configured = settings.whatsapp_cloud_configured
        webhook_ready = settings.whatsapp_webhook_configured
        effective_status = (
            IntegrationStatus.CONNECTED.value
            if is_fully_configured
            else IntegrationStatus.NOT_CONNECTED.value
        )

        # Never pretend WhatsApp is connected when credentials are missing
        if conn.status != effective_status:
            conn.status = effective_status
            if is_fully_configured:
                conn.external_account_id = settings.WHATSAPP_PHONE_NUMBER_ID
                conn.external_account_name = f"Business ID {settings.WHATSAPP_PHONE_NUMBER_ID}"
                source.account_handle = f"WhatsApp Business ({settings.WHATSAPP_PHONE_NUMBER_ID})"
            source.status = effective_status
        db.commit()

        hint: str | None = None
        if not is_fully_configured:
            hint = (
                "WhatsApp Business Cloud API credentials are incomplete. Configure "
                f"{', '.join(missing_vars)} in backend/.env. Only messages intentionally "
                "sent or forwarded to your LifeSync Business number are processed."
            )

        return {
            "provider": self.provider,
            "platform": self.platform,
            "display_name": "WhatsApp Business",
            "status": effective_status,
            "is_configured": is_fully_configured,
            "supports_oauth": False,
            "supports_sync": False,
            "account_email": (
                f"Phone ID: {settings.WHATSAPP_PHONE_NUMBER_ID}"
                if settings.WHATSAPP_PHONE_NUMBER_ID
                else None
            ),
            "account_name": "WhatsApp Business Cloud API",
            "scopes": ["whatsapp_business_messaging"] if is_fully_configured else [],
            "last_synced_at": conn.last_synced_at,
            "last_error": conn.last_error,
            "has_cursor": False,
            "config_hint": hint,
            "details": {
                "webhook_endpoint": "/api/v1/integrations/whatsapp/webhook",
                "webhook_ready": webhook_ready,
                "signature_verification_enabled": bool(settings.WHATSAPP_APP_SECRET),
                "has_verify_token": bool(settings.WHATSAPP_VERIFY_TOKEN),
                "has_access_token": bool(settings.WHATSAPP_ACCESS_TOKEN),
                "has_phone_number_id": bool(settings.WHATSAPP_PHONE_NUMBER_ID),
                "has_app_secret": bool(settings.WHATSAPP_APP_SECRET),
                "privacy_notice": (
                    "Processes only messages intentionally sent or forwarded by you to the "
                    "configured LifeSync WhatsApp Business number."
                ),
            },
        }

    def process_incoming_webhook(
        self,
        db: Session,
        payload: dict[str, Any],
        raw_bytes: bytes,
    ) -> dict[str, Any]:
        """Persist incoming WhatsApp Business text messages with duplicate webhook protection."""
        source = ensure_source_account(db, self.platform)
        conn = ensure_integration_connection(db, self.provider, platform=self.platform)

        parsed_messages, ignored = extract_incoming_whatsapp_messages(payload)
        digest = hash_payload(raw_bytes)

        processed = 0
        duplicates = 0
        conversation_ids: list[str] = []

        for parsed in parsed_messages:
            if self._is_duplicate(db, source.id, parsed.external_message_id):
                duplicates += 1
                logger.info("Skipped duplicate WhatsApp webhook wamid=%s", parsed.external_message_id)
                continue

            conv = self._store_message(db, source.id, parsed)
            db.add(
                WebhookEvent(
                    provider=self.provider,
                    external_event_id=parsed.external_message_id,
                    payload_hash=digest,
                    status="processed",
                    received_at=utcnow(),
                )
            )
            processed += 1
            if conv.id not in conversation_ids:
                conversation_ids.append(conv.id)

        if processed > 0:
            now = utcnow()
            conn.last_synced_at = now
            source.last_synced_at = now
            if settings.whatsapp_cloud_configured:
                conn.status = IntegrationStatus.CONNECTED.value
                source.status = IntegrationStatus.CONNECTED.value

        db.commit()
        logger.info(
            "Processed WhatsApp webhook received=%d processed=%d duplicates=%d ignored=%d",
            len(parsed_messages),
            processed,
            duplicates,
            ignored,
        )
        return {
            "status": "ok",
            "received": len(parsed_messages),
            "processed": processed,
            "duplicates": duplicates,
            "ignored": ignored,
            "conversation_ids": conversation_ids,
        }

    @staticmethod
    def _is_duplicate(db: Session, source_account_id: str, wamid: str) -> bool:
        existing_webhook = (
            db.query(WebhookEvent)
            .filter(
                WebhookEvent.provider == "whatsapp",
                WebhookEvent.external_event_id == wamid,
            )
            .first()
        )
        if existing_webhook is not None:
            return True

        existing_msg = (
            db.query(Message)
            .join(Conversation, Conversation.id == Message.conversation_id)
            .filter(
                Conversation.source_account_id == source_account_id,
                Message.external_message_id == wamid,
            )
            .first()
        )
        return existing_msg is not None

    @staticmethod
    def _store_message(
        db: Session,
        source_account_id: str,
        parsed: ParsedWhatsAppMessage,
    ) -> Conversation:
        thread_key = f"wa:{parsed.sender_wa_id}"
        formatted_phone = f"+{parsed.sender_wa_id.lstrip('+')}"

        conv = (
            db.query(Conversation)
            .filter(
                Conversation.source_account_id == source_account_id,
                Conversation.external_thread_id == thread_key,
            )
            .first()
        )

        if conv is None:
            conv = Conversation(
                source_account_id=source_account_id,
                external_thread_id=thread_key,
                title=parsed.sender_name,
                subtitle=(
                    f"{formatted_phone} · Forwarded to LifeSync"
                    if parsed.is_forwarded
                    else f"{formatted_phone} · WhatsApp Business"
                ),
                snippet=make_snippet(parsed.body),
                conversation_type="chat",
                participants=[
                    {"name": parsed.sender_name, "handle": formatted_phone, "role": "Sender"},
                    {
                        "name": "LifeSync WhatsApp Business",
                        "handle": parsed.display_phone_number or "Business Number",
                        "role": "Business Inbox",
                    },
                ],
                extra_metadata={
                    "origin": "whatsapp_business_cloud_api",
                    "source_channel": "WhatsApp Business Cloud API",
                    "sender_wa_id": parsed.sender_wa_id,
                    "phone_number_id": parsed.phone_number_id,
                    "display_phone_number": parsed.display_phone_number,
                },
                unread_count=1,
                is_pinned=False,
                is_starred=False,
                is_archived=False,
                last_message_at=parsed.sent_at,
                created_at=parsed.sent_at,
                updated_at=parsed.sent_at,
            )
            db.add(conv)
            db.flush()
        else:
            current_last = ensure_utc(conv.last_message_at)
            if current_last is None or parsed.sent_at >= current_last:
                conv.last_message_at = parsed.sent_at
                conv.snippet = make_snippet(parsed.body)
            conv.unread_count = (conv.unread_count or 0) + 1
            conv.updated_at = utcnow()

        msg = Message(
            conversation_id=conv.id,
            external_message_id=parsed.external_message_id,
            sender_name=parsed.sender_name,
            sender_handle=formatted_phone,
            direction="inbound",
            subject=None,
            body=parsed.body,
            extra_metadata={
                "origin": "whatsapp_business_cloud_api",
                "wamid": parsed.external_message_id,
                "message_type": parsed.message_type,
                "forwarded": parsed.is_forwarded,
                "frequently_forwarded": parsed.is_frequently_forwarded,
                "phone_number_id": parsed.phone_number_id,
                "display_phone_number": parsed.display_phone_number,
            },
            is_read=False,
            sent_at=parsed.sent_at,
            created_at=utcnow(),
        )
        db.add(msg)
        db.flush()
        return conv
