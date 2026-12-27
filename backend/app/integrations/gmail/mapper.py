"""Gmail payload parser and mapper into unified Conversation / Message models."""

from __future__ import annotations

import base64
import html
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import getaddresses, parseaddr, parsedate_to_datetime
from typing import Any

_SCRIPT_STYLE_RE = re.compile(r"<(script|style)[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)
_BLOCK_TAG_RE = re.compile(r"</?(p|div|br|li|tr|h[1-6]|blockquote)[^>]*>", re.IGNORECASE)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")


@dataclass
class ParsedGmailMessage:
    external_message_id: str
    external_thread_id: str
    history_id: str | None
    sender_name: str
    sender_handle: str
    recipients: list[dict[str, str]]
    cc: list[dict[str, str]]
    subject: str
    body: str
    snippet: str
    direction: str
    is_read: bool
    is_starred: bool
    sent_at: datetime
    label_ids: list[str] = field(default_factory=list)
    attachments: list[dict[str, Any]] = field(default_factory=list)
    rfc_message_id: str | None = None


def _decode_b64url(data: str | None) -> str:
    if not data:
        return ""
    padded = data + "=" * (-len(data) % 4)
    try:
        raw = base64.urlsafe_b64decode(padded.encode("ascii"))
        return raw.decode("utf-8", errors="replace")
    except Exception:
        return ""


def _html_to_text(raw_html: str) -> str:
    cleaned = _SCRIPT_STYLE_RE.sub("", raw_html)
    cleaned = _BLOCK_TAG_RE.sub("\n", cleaned)
    cleaned = _HTML_TAG_RE.sub("", cleaned)
    cleaned = html.unescape(cleaned)
    lines = [line.strip() for line in cleaned.splitlines()]
    joined = "\n".join(lines)
    return _MULTI_NEWLINE_RE.sub("\n\n", joined).strip()


def _extract_mime_parts(
    payload: dict[str, Any],
    *,
    plain_parts: list[str],
    html_parts: list[str],
    attachments: list[dict[str, Any]],
) -> None:
    mime_type = str(payload.get("mimeType") or "").lower()
    filename = str(payload.get("filename") or "").strip()
    body = payload.get("body") or {}
    body_data = body.get("data")

    if filename:
        size_bytes = int(body.get("size") or 0)
        attachments.append(
            {
                "name": filename,
                "mime_type": mime_type or "application/octet-stream",
                "size": _format_size(size_bytes),
                "size_bytes": size_bytes,
                "attachment_id": body.get("attachmentId"),
            }
        )
    elif mime_type == "text/plain" and body_data:
        plain_parts.append(_decode_b64url(body_data))
    elif mime_type == "text/html" and body_data:
        html_parts.append(_decode_b64url(body_data))

    for part in payload.get("parts") or []:
        if isinstance(part, dict):
            _extract_mime_parts(
                part,
                plain_parts=plain_parts,
                html_parts=html_parts,
                attachments=attachments,
            )


def _format_size(num_bytes: int) -> str:
    if num_bytes <= 0:
        return "0 B"
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{round(num_bytes / 1024)} KB"
    return f"{num_bytes / (1024 * 1024):.1f} MB"


def _parse_timestamp(raw_message: dict[str, Any], date_header: str | None) -> datetime:
    internal_ms = raw_message.get("internalDate")
    if internal_ms is not None:
        try:
            return datetime.fromtimestamp(int(internal_ms) / 1000.0, tz=timezone.utc)
        except (ValueError, TypeError, OSError):
            pass
    if date_header:
        try:
            parsed = parsedate_to_datetime(date_header)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed.astimezone(timezone.utc)
        except (ValueError, TypeError):
            pass
    return datetime.now(timezone.utc)


def _parse_address_list(header_value: str | None) -> list[dict[str, str]]:
    if not header_value:
        return []
    result: list[dict[str, str]] = []
    for name, addr in getaddresses([header_value]):
        clean_addr = addr.strip()
        if not clean_addr:
            continue
        clean_name = name.strip() or clean_addr.split("@")[0]
        result.append({"name": clean_name, "handle": clean_addr})
    return result


def parse_gmail_message(
    raw_message: dict[str, Any],
    *,
    account_email: str | None = None,
) -> ParsedGmailMessage:
    """Parse a raw Gmail API v1 message resource into a normalized structure."""
    msg_id = str(raw_message.get("id") or "")
    thread_id = str(raw_message.get("threadId") or msg_id)
    history_id = str(raw_message["historyId"]) if raw_message.get("historyId") else None
    label_ids = [str(lbl) for lbl in (raw_message.get("labelIds") or [])]

    payload = raw_message.get("payload") or {}
    headers_map: dict[str, str] = {}
    for hdr in payload.get("headers") or []:
        name = str(hdr.get("name") or "").lower()
        value = str(hdr.get("value") or "")
        if name and name not in headers_map:
            headers_map[name] = value

    from_name, from_email = parseaddr(headers_map.get("from", ""))
    sender_handle = from_email.strip() or "unknown@gmail.com"
    sender_name = from_name.strip() or sender_handle.split("@")[0]

    recipients = _parse_address_list(headers_map.get("to"))
    cc = _parse_address_list(headers_map.get("cc"))
    subject = headers_map.get("subject", "").strip() or "(No Subject)"
    rfc_message_id = headers_map.get("message-id", "").strip() or None

    plain_parts: list[str] = []
    html_parts: list[str] = []
    attachments: list[dict[str, Any]] = []
    _extract_mime_parts(
        payload,
        plain_parts=plain_parts,
        html_parts=html_parts,
        attachments=attachments,
    )

    body_text = "\n\n".join(p.strip() for p in plain_parts if p.strip()).strip()
    if not body_text and html_parts:
        body_text = _html_to_text("\n".join(html_parts))
    snippet = html.unescape(str(raw_message.get("snippet") or "")).strip()
    if not body_text:
        body_text = snippet or "(Empty email body)"

    is_sent = "SENT" in label_ids or (
        bool(account_email) and sender_handle.lower() == account_email.lower()
    )
    direction = "outbound" if is_sent else "inbound"
    is_read = "UNREAD" not in label_ids
    is_starred = "STARRED" in label_ids
    sent_at = _parse_timestamp(raw_message, headers_map.get("date"))

    return ParsedGmailMessage(
        external_message_id=msg_id,
        external_thread_id=thread_id,
        history_id=history_id,
        sender_name=sender_name,
        sender_handle=sender_handle,
        recipients=recipients,
        cc=cc,
        subject=subject,
        body=body_text,
        snippet=snippet or body_text[:120],
        direction=direction,
        is_read=is_read,
        is_starred=is_starred,
        sent_at=sent_at,
        label_ids=label_ids,
        attachments=attachments,
        rfc_message_id=rfc_message_id,
    )


def build_message_metadata(parsed: ParsedGmailMessage) -> dict[str, Any]:
    return {
        "origin": "gmail_api",
        "gmail_message_id": parsed.external_message_id,
        "gmail_thread_id": parsed.external_thread_id,
        "rfc_message_id": parsed.rfc_message_id,
        "label_ids": parsed.label_ids,
        "to": [r["handle"] for r in parsed.recipients],
        "cc": [r["handle"] for r in parsed.cc],
        "attachments": parsed.attachments,
    }


def merge_participants(
    existing: list[dict[str, Any]] | None,
    parsed: ParsedGmailMessage,
    account_email: str | None,
) -> list[dict[str, Any]]:
    by_handle: dict[str, dict[str, Any]] = {}
    for p in existing or []:
        handle = str(p.get("handle") or "").lower()
        if handle:
            by_handle[handle] = dict(p)

    def _add(name: str, handle: str, role: str) -> None:
        key = handle.lower()
        if key not in by_handle:
            effective_role = "You" if (account_email and key == account_email.lower()) else role
            by_handle[key] = {"name": name, "handle": handle, "role": effective_role}

    _add(parsed.sender_name, parsed.sender_handle, "Sender")
    for r in parsed.recipients:
        _add(r["name"], r["handle"], "Recipient")
    for r in parsed.cc:
        _add(r["name"], r["handle"], "CC")

    return list(by_handle.values())
