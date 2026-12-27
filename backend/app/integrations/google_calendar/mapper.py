"""Google Calendar event parser and mapper into Conversation (type=event) & Message."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


@dataclass
class ParsedCalendarEvent:
    external_event_id: str
    title: str
    description: str
    status: str  # confirmed | tentative | cancelled
    is_cancelled: bool
    start_raw: str | None
    end_raw: str | None
    start_dt: datetime | None
    end_dt: datetime | None
    is_all_day: bool
    location: str | None
    organizer_name: str
    organizer_email: str
    attendees: list[dict[str, Any]] = field(default_factory=list)
    html_link: str | None = None
    meeting_link: str | None = None
    etag: str | None = None
    updated_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


def _parse_iso_datetime(raw: str | None) -> tuple[datetime | None, bool]:
    if not raw:
        return None, False
    # All-day date format YYYY-MM-DD
    if len(raw) == 10 and raw.count("-") == 2:
        try:
            dt = datetime.strptime(raw, "%Y-%m-%d").replace(tzinfo=timezone.utc)
            return dt, True
        except ValueError:
            return None, True
    try:
        normalized = raw.replace("Z", "+00:00")
        dt = datetime.fromisoformat(normalized)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc), False
    except ValueError:
        return None, False


def _format_event_labels(
    start_dt: datetime | None,
    end_dt: datetime | None,
    is_all_day: bool,
) -> tuple[str, str, str]:
    """Return (subtitle, date_label, time_label) for UI cards."""
    if start_dt is None:
        return "Calendar Event", "Date unavailable", ""

    date_short = start_dt.strftime("%d %b %Y")
    date_label = start_dt.strftime("%A, %d %B %Y")

    if is_all_day:
        return f"{date_short} · All day", date_label, "All day"

    start_time_str = start_dt.strftime("%I:%M %p").lstrip("0")
    if end_dt is not None:
        end_time_str = end_dt.strftime("%I:%M %p").lstrip("0")
        time_label = f"{start_time_str} – {end_time_str} UTC"
        subtitle = f"{date_short} · {start_time_str} – {end_time_str}"
    else:
        time_label = f"{start_time_str} UTC"
        subtitle = f"{date_short} · {start_time_str}"
    return subtitle, date_label, time_label


def parse_calendar_event(raw_event: dict[str, Any]) -> ParsedCalendarEvent:
    """Normalize a Google Calendar v3 event resource."""
    event_id = str(raw_event.get("id") or "")
    status = str(raw_event.get("status") or "confirmed").lower()
    is_cancelled = status == "cancelled"

    title = str(raw_event.get("summary") or "").strip() or (
        "Cancelled Event" if is_cancelled else "(Untitled Event)"
    )
    description = str(raw_event.get("description") or "").strip()

    start_obj = raw_event.get("start") or {}
    end_obj = raw_event.get("end") or {}
    start_raw = start_obj.get("dateTime") or start_obj.get("date")
    end_raw = end_obj.get("dateTime") or end_obj.get("date")

    start_dt, is_all_day = _parse_iso_datetime(start_raw)
    end_dt, _ = _parse_iso_datetime(end_raw)

    organizer = raw_event.get("organizer") or {}
    organizer_email = str(organizer.get("email") or "calendar-notification@google.com")
    organizer_name = str(organizer.get("displayName") or organizer_email.split("@")[0])

    location = str(raw_event.get("location") or "").strip() or None
    meeting_link = str(raw_event.get("hangoutLink") or "").strip() or None
    if not meeting_link:
        conf = raw_event.get("conferenceData") or {}
        for entry in conf.get("entryPoints") or []:
            if entry.get("entryPointType") == "video" and entry.get("uri"):
                meeting_link = str(entry["uri"])
                break

    attendees: list[dict[str, Any]] = []
    for att in raw_event.get("attendees") or []:
        email = str(att.get("email") or "").strip()
        if not email:
            continue
        name = str(att.get("displayName") or email.split("@")[0]).strip()
        attendees.append(
            {
                "name": name,
                "handle": email,
                "role": "Organizer" if att.get("organizer") else "Attendee",
                "response_status": str(att.get("responseStatus") or "needsAction"),
            }
        )

    updated_dt, _ = _parse_iso_datetime(raw_event.get("updated") or raw_event.get("created"))
    if updated_dt is None:
        updated_dt = start_dt or datetime.now(timezone.utc)

    return ParsedCalendarEvent(
        external_event_id=event_id,
        title=title,
        description=description,
        status=status,
        is_cancelled=is_cancelled,
        start_raw=start_raw,
        end_raw=end_raw,
        start_dt=start_dt,
        end_dt=end_dt,
        is_all_day=is_all_day,
        location=location or meeting_link,
        organizer_name=organizer_name,
        organizer_email=organizer_email,
        attendees=attendees,
        html_link=raw_event.get("htmlLink"),
        meeting_link=meeting_link,
        etag=raw_event.get("etag"),
        updated_at=updated_dt,
    )


def build_event_participants(parsed: ParsedCalendarEvent) -> list[dict[str, Any]]:
    by_handle: dict[str, dict[str, Any]] = {}
    if parsed.organizer_email:
        by_handle[parsed.organizer_email.lower()] = {
            "name": parsed.organizer_name,
            "handle": parsed.organizer_email,
            "role": "Organizer",
        }
    for att in parsed.attendees:
        key = att["handle"].lower()
        if key not in by_handle:
            by_handle[key] = {
                "name": att["name"],
                "handle": att["handle"],
                "role": att.get("role", "Attendee"),
            }
    return list(by_handle.values())


def build_event_conversation_metadata(parsed: ParsedCalendarEvent) -> dict[str, Any]:
    return {
        "origin": "google_calendar_api",
        "source_channel": "Google Calendar",
        "external_event_id": parsed.external_event_id,
        "event_status": parsed.status,
        "is_cancelled": parsed.is_cancelled,
        "start_time": parsed.start_raw,
        "end_time": parsed.end_raw,
        "is_all_day": parsed.is_all_day,
        "location": parsed.location,
        "meeting_link": parsed.meeting_link,
        "organizer": parsed.organizer_name,
        "organizer_email": parsed.organizer_email,
        "attendees": parsed.attendees,
        "html_link": parsed.html_link,
        "etag": parsed.etag,
    }


def build_event_message_payload(parsed: ParsedCalendarEvent) -> tuple[str, str, dict[str, Any]]:
    """Return (subtitle, body, message_metadata) compatible with Stage 1 Event Card UI."""
    subtitle, date_label, time_label = _format_event_labels(
        parsed.start_dt,
        parsed.end_dt,
        parsed.is_all_day,
    )
    if parsed.is_cancelled:
        subtitle = f"Cancelled · {subtitle}"

    status_label = parsed.status.capitalize()
    body = parsed.description or (
        "This calendar event has been cancelled or deleted."
        if parsed.is_cancelled
        else f"Scheduled event: {parsed.title}"
    )

    msg_metadata = {
        "origin": "google_calendar_api",
        "external_event_id": parsed.external_event_id,
        "event_status": parsed.status,
        "start_time": parsed.start_raw,
        "end_time": parsed.end_raw,
        "location": parsed.location,
        "attendees": parsed.attendees,
        "organizer": parsed.organizer_name,
        "organizer_email": parsed.organizer_email,
        "html_link": parsed.html_link,
        "event_card": {
            "title": parsed.title,
            "date_label": date_label,
            "time_label": time_label,
            "location": parsed.location or "No location specified",
            "status": status_label,
            "organizer": parsed.organizer_name,
        },
    }
    return subtitle, body, msg_metadata
