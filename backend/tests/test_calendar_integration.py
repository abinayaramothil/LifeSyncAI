"""Automated mocked tests for Module 2: Google Calendar OAuth & incremental event sync."""

from __future__ import annotations

import httpx

from app.config import settings
from app.integrations.google_calendar.mapper import parse_calendar_event
from app.integrations.google_calendar.service import GoogleCalendarIntegrationService
from app.main import app
from app.models import Conversation, IntegrationConnection
from app.routers.calendar import get_calendar_service


def _configure_google(monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "test-cal-client-id")
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_SECRET", "test-cal-client-secret")


def test_calendar_event_mapping():
    raw = {
        "id": "evt-101",
        "etag": '"etag-1"',
        "status": "confirmed",
        "summary": "Architecture Design Review",
        "description": "Review Stage 2 integrations and database migrations.",
        "location": "Room 302",
        "start": {"dateTime": "2026-12-29T10:00:00Z"},
        "end": {"dateTime": "2026-12-29T11:30:00Z"},
        "organizer": {"displayName": "Dr. Kavitha", "email": "kavitha@college.edu"},
        "attendees": [
            {"displayName": "Haripriya", "email": "haripriya@example.com", "responseStatus": "accepted"},
            {"displayName": "Abdiel", "email": "abdiel@example.com", "responseStatus": "tentative"},
        ],
        "htmlLink": "https://calendar.google.com/event?eid=evt-101",
    }
    parsed = parse_calendar_event(raw)
    assert parsed.external_event_id == "evt-101"
    assert parsed.title == "Architecture Design Review"
    assert parsed.location == "Room 302"
    assert parsed.organizer_name == "Dr. Kavitha"
    assert parsed.status == "confirmed"
    assert parsed.is_cancelled is False
    assert len(parsed.attendees) == 2


def test_calendar_oauth_pagination_updates_cancellations_and_410_fallback(client, db_session, monkeypatch):
    _configure_google(monkeypatch)
    step = {"mode": "initial"}

    evt1 = {
        "id": "gcal-real-1",
        "etag": '"v1"',
        "status": "confirmed",
        "summary": "Sprint Planning",
        "description": "Plan sprint 4 tasks",
        "location": "Google Meet",
        "start": {"dateTime": "2026-12-29T09:00:00Z"},
        "end": {"dateTime": "2026-12-29T10:00:00Z"},
        "organizer": {"displayName": "Lead", "email": "lead@example.com"},
        "attendees": [{"displayName": "Dev", "email": "dev@example.com"}],
    }
    evt2 = {
        "id": "gcal-real-2",
        "etag": '"v1"',
        "status": "confirmed",
        "summary": "Dentist Appointment",
        "description": "Annual checkup",
        "location": "Smile Clinic",
        "start": {"dateTime": "2026-12-30T15:00:00Z"},
        "end": {"dateTime": "2026-12-30T16:00:00Z"},
        "organizer": {"displayName": "Clinic", "email": "clinic@example.com"},
    }

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == "https://oauth2.googleapis.com/token":
            return httpx.Response(200, json={"access_token": "cal-tok", "refresh_token": "cal-ref", "expires_in": 3600})
        if url.endswith("/calendars/primary"):
            return httpx.Response(200, json={"id": "user@gmail.com", "summary": "Primary Calendar", "timeZone": "Asia/Kolkata"})
        if "/calendars/primary/events" in url:
            if step["mode"] == "initial":
                if not request.url.params.get("pageToken"):
                    return httpx.Response(200, json={"items": [evt1], "nextPageToken": "p2"})
                return httpx.Response(200, json={"items": [evt2], "nextSyncToken": "sync-tok-1"})
            if step["mode"] == "incremental_update_and_cancel":
                assert request.url.params.get("syncToken") == "sync-tok-1"
                updated_evt1 = {**evt1, "etag": '"v2"', "summary": "Sprint Planning (Moved)", "location": "Lab 404"}
                cancelled_evt2 = {"id": "gcal-real-2", "etag": '"v2"', "status": "cancelled"}
                ghost_cancelled = {"id": "never-existed", "status": "cancelled"}
                return httpx.Response(
                    200,
                    json={"items": [updated_evt1, cancelled_evt2, ghost_cancelled], "nextSyncToken": "sync-tok-2"},
                )
            if step["mode"] == "expired_410":
                if request.url.params.get("syncToken"):
                    return httpx.Response(410, json={"error": {"message": "Sync token is no longer valid"}})
                return httpx.Response(200, json={"items": [evt1], "nextSyncToken": "sync-tok-3"})
        return httpx.Response(404)

    mock_client = httpx.Client(transport=httpx.MockTransport(handler))
    service = GoogleCalendarIntegrationService(http_client=mock_client, backoff_base=0.0)
    app.dependency_overrides[get_calendar_service] = lambda: service

    try:
        state = client.get("/api/v1/integrations/calendar/connect").json()["state"]
        cb = client.get(f"/api/v1/integrations/calendar/callback?code=cal-code&state={state}&format=json")
        assert cb.status_code == 200
        assert cb.json()["account_email"] == "user@gmail.com"

        # 1. Initial paginated sync
        s1 = client.post("/api/v1/integrations/calendar/sync")
        assert s1.status_code == 200
        d1 = s1.json()
        assert d1["items_created"] == 2
        assert d1["cursor_after"] == "sync-tok-1"

        c1 = db_session.query(Conversation).filter_by(external_thread_id="gcal-real-1").one()
        assert c1.conversation_type == "event"
        assert c1.extra_metadata["location"] == "Google Meet"

        # 2. Incremental update & cancellation (no duplicates!)
        step["mode"] = "incremental_update_and_cancel"
        s2 = client.post("/api/v1/integrations/calendar/sync")
        assert s2.status_code == 200
        d2 = s2.json()
        assert d2["items_created"] == 0
        assert d2["items_updated"] == 2
        assert d2["items_skipped"] == 1
        assert d2["cursor_after"] == "sync-tok-2"

        db_session.refresh(c1)
        assert c1.title == "Sprint Planning (Moved)"
        assert c1.extra_metadata["location"] == "Lab 404"
        assert db_session.query(Conversation).filter_by(external_thread_id="gcal-real-1").count() == 1

        c2 = db_session.query(Conversation).filter_by(external_thread_id="gcal-real-2").one()
        assert c2.extra_metadata["event_status"] == "cancelled"
        assert c2.extra_metadata["is_cancelled"] is True
        assert c2.subtitle.startswith("Cancelled")
        assert db_session.query(Conversation).filter_by(external_thread_id="never-existed").count() == 0

        # 3. 410 Gone syncToken fallback to full resync
        step["mode"] = "expired_410"
        s3 = client.post("/api/v1/integrations/calendar/sync")
        assert s3.status_code == 200
        assert s3.json()["cursor_after"] == "sync-tok-3"

        # 4. Disconnect
        disc = client.post("/api/v1/integrations/calendar/disconnect")
        assert disc.status_code == 200
        assert disc.json()["status"] == "not_connected"
        conn = db_session.query(IntegrationConnection).filter_by(provider="calendar").one()
        assert conn.encrypted_access_token is None
    finally:
        app.dependency_overrides.pop(get_calendar_service, None)
        mock_client.close()
