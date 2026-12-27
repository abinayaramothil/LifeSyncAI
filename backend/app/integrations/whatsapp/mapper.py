"""WhatsApp Business Cloud API webhook payload parsing and Conversation/Message mapping."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


@dataclass
class ParsedWhatsAppMessage:
    external_message_id: str  # wamid.*
    sender_wa_id: str
    sender_name: str
    body: str
    message_type: str
    sent_at: datetime
    is_forwarded: bool = False
    is_frequently_forwarded: bool = False
    phone_number_id: str | None = None
    display_phone_number: str | None = None
    raw_context: dict[str, Any] = field(default_factory=dict)


def _parse_unix_timestamp(raw_ts: str | int | None) -> datetime:
    if raw_ts is None:
        return datetime.now(timezone.utc)
    try:
        return datetime.fromtimestamp(int(raw_ts), tz=timezone.utc)
    except (ValueError, TypeError, OSError):
        return datetime.now(timezone.utc)


def extract_incoming_whatsapp_messages(payload: dict[str, Any]) -> tuple[list[ParsedWhatsAppMessage], int]:
    """Parse Meta WhatsApp Business Cloud API webhook JSON into normalized incoming messages.

    Only processes messages intentionally sent or forwarded to the configured Business number.
    Returns (parsed_messages, ignored_count).
    """
    if payload.get("object") != "whatsapp_business_account":
        return [], 0

    parsed_messages: list[ParsedWhatsAppMessage] = []
    ignored = 0

    for entry in payload.get("entry") or []:
        if not isinstance(entry, dict):
            continue
        for change in entry.get("changes") or []:
            if not isinstance(change, dict) or change.get("field") != "messages":
                continue
            value = change.get("value") or {}
            if not isinstance(value, dict):
                continue

            metadata = value.get("metadata") or {}
            phone_number_id = str(metadata.get("phone_number_id") or "") or None
            display_phone = str(metadata.get("display_phone_number") or "") or None

            # Map wa_id -> profile.name from contacts array
            contacts_by_wa_id: dict[str, str] = {}
            for contact in value.get("contacts") or []:
                if not isinstance(contact, dict):
                    continue
                wa_id = str(contact.get("wa_id") or "").strip()
                profile = contact.get("profile") or {}
                name = str(profile.get("name") or "").strip()
                if wa_id and name:
                    contacts_by_wa_id[wa_id] = name

            for raw_msg in value.get("messages") or []:
                if not isinstance(raw_msg, dict):
                    ignored += 1
                    continue

                wamid = str(raw_msg.get("id") or "").strip()
                sender_wa_id = str(raw_msg.get("from") or "").strip()
                msg_type = str(raw_msg.get("type") or "unknown").lower()

                if not wamid or not sender_wa_id:
                    ignored += 1
                    continue

                if msg_type == "text":
                    text_obj = raw_msg.get("text") or {}
                    body = str(text_obj.get("body") or "").strip()
                    if not body:
                        ignored += 1
                        continue
                else:
                    # Gracefully acknowledge unsupported/non-text payloads without crashing
                    ignored += 1
                    continue

                context = raw_msg.get("context") or {}
                is_forwarded = bool(context.get("forwarded") or context.get("frequently_forwarded"))
                is_freq_forwarded = bool(context.get("frequently_forwarded"))

                sender_display = contacts_by_wa_id.get(sender_wa_id) or f"+{sender_wa_id.lstrip('+')}"
                sent_at = _parse_unix_timestamp(raw_msg.get("timestamp"))

                parsed_messages.append(
                    ParsedWhatsAppMessage(
                        external_message_id=wamid,
                        sender_wa_id=sender_wa_id,
                        sender_name=sender_display,
                        body=body,
                        message_type=msg_type,
                        sent_at=sent_at,
                        is_forwarded=is_forwarded,
                        is_frequently_forwarded=is_freq_forwarded,
                        phone_number_id=phone_number_id,
                        display_phone_number=display_phone,
                        raw_context=context if isinstance(context, dict) else {},
                    )
                )

    return parsed_messages, ignored
