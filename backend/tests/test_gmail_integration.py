"""Automated mocked tests for Module 1: Gmail OAuth 2.0 & incremental synchronization."""

from __future__ import annotations

import base64
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import httpx

from app.config import settings
from app.integrations.gmail.mapper import parse_gmail_message
from app.integrations.gmail.service import GmailIntegrationService
from app.main import app
from app.models import Conversation, IntegrationConnection, Message, utcnow
from app.routers.gmail import get_gmail_service
from app.security import decrypt_secret


def _b64url(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode("utf-8")).decode("ascii").rstrip("=")


def _sample_gmail_raw(
    msg_id: str,
    thread_id: str,
    *,
    sender: str = "Alice Dev <alice@example.com>",
    to: str = "user@gmail.com",
    subject: str = "Stage 2 Real Email",
    body_text: str | None = "Hello from real Gmail sync!",
    body_html: str | None = None,
    internal_ms: int = 1766800000000,
    labels: list[str] | None = None,
    history_id: str = "5001",
    attachment_name: str | None = None,
) -> dict:
    parts = []
    if body_text is not None:
        parts.append({"mimeType": "text/plain", "body": {"data": _b64url(body_text)}})
    if body_html is not None:
        parts.append({"mimeType": "text/html", "body": {"data": _b64url(body_html)}})
    if attachment_name:
        parts.append(
            {
                "mimeType": "application/pdf",
                "filename": attachment_name,
                "body": {"size": 20480, "attachmentId": "att-1"},
            }
        )

    return {
        "id": msg_id,
        "threadId": thread_id,
        "historyId": history_id,
        "internalDate": str(internal_ms),
        "labelIds": labels if labels is not None else ["INBOX", "UNREAD"],
        "snippet": (body_text or "HTML snippet")[:80],
        "payload": {
            "mimeType": "multipart/mixed",
            "headers": [
                {"name": "From", "value": sender},
                {"name": "To", "value": to},
                {"name": "Subject", "value": subject},
                {"name": "Message-ID", "value": f"<{msg_id}@mail.gmail.com>"},
            ],
            "parts": parts,
        },
    }


def _configure_google(monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "test-google-client-id")
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_SECRET", "test-google-client-secret")


def test_gmail_email_parsing_plain_html_and_attachments():
    # Plain text + attachment
    raw = _sample_gmail_raw(
        "m-1",
        "t-1",
        sender="Prof. Rao <rao@uni.edu>",
        subject="Thesis Review",
        body_text="Please review the attached PDF.",
        attachment_name="thesis_notes.pdf",
        labels=["INBOX", "UNREAD", "STARRED"],
    )
    parsed = parse_gmail_message(raw, account_email="student@gmail.com")
    assert parsed.external_message_id == "m-1"
    assert parsed.external_thread_id == "t-1"
    assert parsed.sender_name == "Prof. Rao"
    assert parsed.sender_handle == "rao@uni.edu"
    assert parsed.subject == "Thesis Review"
    assert parsed.body == "Please review the attached PDF."
    assert parsed.direction == "inbound"
    assert parsed.is_read is False
    assert parsed.is_starred is True
    assert len(parsed.attachments) == 1
    assert parsed.attachments[0]["name"] == "thesis_notes.pdf"

    # HTML-only fallback + outbound SENT detection
    html_raw = _sample_gmail_raw(
        "m-2",
        "t-1",
        sender="Me <student@gmail.com>",
        to="Prof. Rao <rao@uni.edu>",
        subject="Re: Thesis Review",
        body_text=None,
        body_html="<html><style>p{color:red}</style><body><p>Sounds <b>great</b>!</p></body></html>",
        labels=["SENT"],
    )
    parsed_html = parse_gmail_message(html_raw, account_email="student@gmail.com")
    assert "Sounds great!" in parsed_html.body
    assert "color:red" not in parsed_html.body
    assert parsed_html.direction == "outbound"
    assert parsed_html.is_read is True


def test_gmail_unconfigured_connect_returns_clear_error(client, monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "")
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_SECRET", "")

    status_res = client.get("/api/v1/integrations/gmail/status")
    assert status_res.status_code == 200
    status_body = status_res.json()
    assert status_body["is_configured"] is False
    assert status_body["status"] == "not_connected"

    connect_res = client.get("/api/v1/integrations/gmail/connect")
    assert connect_res.status_code == 400
    assert "GOOGLE_CLIENT_ID" in connect_res.json()["detail"]


def test_gmail_oauth_flow_encrypted_tokens_and_state_validation(client, db_session, monkeypatch):
    _configure_google(monkeypatch)

    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == "https://oauth2.googleapis.com/token":
            return httpx.Response(
                200,
                json={
                    "access_token": "ya29.real-access-token",
                    "refresh_token": "1//real-refresh-token",
                    "expires_in": 3600,
                    "token_type": "Bearer",
                    "scope": "https://www.googleapis.com/auth/gmail.readonly",
                },
            )
        if str(request.url) == "https://gmail.googleapis.com/gmail/v1/users/me/profile":
            return httpx.Response(
                200,
                json={"emailAddress": "real.user@gmail.com", "historyId": "9000"},
            )
        return httpx.Response(404)

    mock_client = httpx.Client(transport=httpx.MockTransport(handler))
    service = GmailIntegrationService(http_client=mock_client, backoff_base=0.0)
    app.dependency_overrides[get_gmail_service] = lambda: service

    try:
        connect_res = client.get("/api/v1/integrations/gmail/connect")
        assert connect_res.status_code == 200
        connect_data = connect_res.json()
        parsed_url = urlparse(connect_data["auth_url"])
        qs = parse_qs(parsed_url.query)
        assert qs["scope"] == ["https://www.googleapis.com/auth/gmail.readonly"]
        assert qs["access_type"] == ["offline"]
        assert qs["code_challenge_method"] == ["S256"]
        state = connect_data["state"]

        # Invalid state rejected
        bad_cb = client.get("/api/v1/integrations/gmail/callback?code=abc&state=wrong-state&format=json")
        assert bad_cb.status_code == 400

        # Valid callback succeeds
        cb = client.get(f"/api/v1/integrations/gmail/callback?code=auth-code-123&state={state}&format=json")
        assert cb.status_code == 200
        assert cb.json()["status"] == "connected"
        assert cb.json()["account_email"] == "real.user@gmail.com"

        # Replay of same state is rejected
        replay = client.get(f"/api/v1/integrations/gmail/callback?code=auth-code-123&state={state}&format=json")
        assert replay.status_code == 400

        # Verify tokens are encrypted in DB (never stored in plaintext)
        conn = db_session.query(IntegrationConnection).filter_by(provider="gmail").one()
        assert conn.status == "connected"
        assert conn.external_account_id == "real.user@gmail.com"
        assert conn.encrypted_access_token is not None
        assert conn.encrypted_refresh_token is not None
        assert "ya29.real-access-token" not in conn.encrypted_access_token
        assert "1//real-refresh-token" not in conn.encrypted_refresh_token
        assert decrypt_secret(conn.encrypted_access_token) == "ya29.real-access-token"
        assert decrypt_secret(conn.encrypted_refresh_token) == "1//real-refresh-token"
    finally:
        app.dependency_overrides.pop(get_gmail_service, None)
        mock_client.close()


def test_gmail_pagination_deduplication_and_incremental_sync(client, db_session, monkeypatch):
    _configure_google(monkeypatch)

    msg1 = _sample_gmail_raw("gm-real-1", "th-real-1", subject="Flight Confirmation", body_text="Flight departs 9 AM", history_id="10010", internal_ms=1766800100000)
    msg2 = _sample_gmail_raw("gm-real-2", "th-real-1", subject="Re: Flight Confirmation", body_text="Gate updated to B4", history_id="10020", internal_ms=1766800200000)
    msg3 = _sample_gmail_raw("gm-real-3", "th-real-2", subject="New Incremental Email", body_text="Arrived after initial sync", history_id="10050", internal_ms=1766800900000)
    raw_by_id = {"gm-real-1": msg1, "gm-real-2": msg2, "gm-real-3": msg3}
    phase = {"step": "initial"}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://oauth2.googleapis.com/token"):
            return httpx.Response(200, json={"access_token": "tok-1", "refresh_token": "ref-1", "expires_in": 3600})
        if url.endswith("/profile"):
            return httpx.Response(200, json={"emailAddress": "sync@gmail.com", "historyId": "10020"})
        if "/messages?" in url or url.endswith("/messages"):
            page_token = request.url.params.get("pageToken")
            if not page_token:
                return httpx.Response(200, json={"messages": [{"id": "gm-real-1", "threadId": "th-real-1"}], "nextPageToken": "page-2"})
            return httpx.Response(200, json={"messages": [{"id": "gm-real-2", "threadId": "th-real-1"}]})
        if "/history?" in url:
            if phase["step"] == "repeat_no_new":
                return httpx.Response(200, json={"historyId": "10020", "history": [{"messagesAdded": [{"message": {"id": "gm-real-2", "threadId": "th-real-1"}}]}]})
            return httpx.Response(200, json={"historyId": "10050", "history": [{"messagesAdded": [{"message": {"id": "gm-real-3", "threadId": "th-real-2"}}]}]})
        for mid, payload in raw_by_id.items():
            if f"/messages/{mid}" in url:
                return httpx.Response(200, json=payload)
        return httpx.Response(404)

    mock_client = httpx.Client(transport=httpx.MockTransport(handler))
    service = GmailIntegrationService(http_client=mock_client, backoff_base=0.0)
    app.dependency_overrides[get_gmail_service] = lambda: service

    try:
        state = client.get("/api/v1/integrations/gmail/connect").json()["state"]
        assert client.get(f"/api/v1/integrations/gmail/callback?code=c1&state={state}&format=json").status_code == 200

        # 1. Initial paginated sync imports both messages into one thread
        sync1 = client.post("/api/v1/integrations/gmail/sync")
        assert sync1.status_code == 200
        body1 = sync1.json()
        assert body1["items_fetched"] == 2
        assert body1["items_created"] == 2
        assert body1["items_skipped"] == 0
        assert body1["cursor_after"] == "10020"

        conv = db_session.query(Conversation).filter_by(external_thread_id="th-real-1").one()
        assert conv.title == "Flight Confirmation"
        assert conv.conversation_type == "email"
        assert len(conv.messages) == 2

        # 2. Duplicate detection on re-sync
        phase["step"] = "repeat_no_new"
        sync2 = client.post("/api/v1/integrations/gmail/sync")
        assert sync2.status_code == 200
        assert sync2.json()["items_created"] == 0
        assert sync2.json()["items_skipped"] == 1
        assert db_session.query(Message).filter_by(external_message_id="gm-real-2").count() == 1

        # 3. Incremental sync picks up msg3 via historyId
        phase["step"] = "incremental_new"
        sync3 = client.post("/api/v1/integrations/gmail/sync")
        assert sync3.status_code == 200
        assert sync3.json()["items_created"] == 1
        assert sync3.json()["cursor_after"] == "10050"
        assert db_session.query(Conversation).filter_by(external_thread_id="th-real-2").count() == 1
    finally:
        app.dependency_overrides.pop(get_gmail_service, None)
        mock_client.close()


def test_gmail_token_refresh_revoked_and_disconnect(client, db_session, monkeypatch):
    _configure_google(monkeypatch)
    refresh_mode = {"fail": False}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == "https://oauth2.googleapis.com/token":
            body = request.content.decode("utf-8")
            if "grant_type=refresh_token" in body:
                if refresh_mode["fail"]:
                    return httpx.Response(400, json={"error": "invalid_grant", "error_description": "Token has been expired or revoked."})
                return httpx.Response(200, json={"access_token": "refreshed-tok", "expires_in": 3600})
            return httpx.Response(200, json={"access_token": "old-tok", "refresh_token": "ref-tok", "expires_in": 3600})
        if url.startswith("https://oauth2.googleapis.com/revoke"):
            return httpx.Response(200)
        if url.endswith("/profile"):
            return httpx.Response(200, json={"emailAddress": "refresh@gmail.com", "historyId": "100"})
        if "/messages" in url:
            return httpx.Response(200, json={"messages": []})
        if "/history" in url:
            return httpx.Response(200, json={"historyId": "100", "history": []})
        return httpx.Response(404)

    mock_client = httpx.Client(transport=httpx.MockTransport(handler))
    service = GmailIntegrationService(http_client=mock_client, backoff_base=0.0)
    app.dependency_overrides[get_gmail_service] = lambda: service

    try:
        state = client.get("/api/v1/integrations/gmail/connect").json()["state"]
        assert client.get(f"/api/v1/integrations/gmail/callback?code=c2&state={state}&format=json").status_code == 200

        # Force token expiry -> automatic refresh succeeds
        conn = db_session.query(IntegrationConnection).filter_by(provider="gmail").one()
        conn.token_expires_at = utcnow() - timedelta(minutes=5)
        db_session.commit()

        ok_sync = client.post("/api/v1/integrations/gmail/sync")
        assert ok_sync.status_code == 200
        db_session.refresh(conn)
        assert decrypt_secret(conn.encrypted_access_token) == "refreshed-tok"

        # Force expiry + revoked refresh token -> transitions cleanly to auth_required
        conn.token_expires_at = utcnow() - timedelta(minutes=5)
        db_session.commit()
        refresh_mode["fail"] = True

        revoked_sync = client.post("/api/v1/integrations/gmail/sync")
        assert revoked_sync.status_code == 401
        status_after = client.get("/api/v1/integrations/gmail/status").json()
        assert status_after["status"] == "auth_required"
        assert "revoked" in (status_after["last_error"] or "").lower()

        # Disconnect clears tokens & status
        disc = client.post("/api/v1/integrations/gmail/disconnect")
        assert disc.status_code == 200
        assert disc.json()["status"] == "not_connected"
        db_session.refresh(conn)
        assert conn.encrypted_access_token is None
        assert conn.encrypted_refresh_token is None
    finally:
        app.dependency_overrides.pop(get_gmail_service, None)
        mock_client.close()


def test_gmail_expired_history_fallback_and_rate_limit_retry(client, db_session, monkeypatch):
    _configure_google(monkeypatch)
    attempts = {"messages_calls": 0}
    raw_msg = _sample_gmail_raw(
        "gm-fallback-1",
        "th-fallback-1",
        subject="Recovered after 404 history",
        body_text="Fallback list sync succeeded after transient 429.",
        history_id="22222",
    )

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == "https://oauth2.googleapis.com/token":
            return httpx.Response(200, json={"access_token": "tok-fb", "refresh_token": "ref-fb", "expires_in": 3600})
        if url.endswith("/profile"):
            return httpx.Response(200, json={"emailAddress": "fb@gmail.com", "historyId": "22222"})
        if "/history" in url:
            return httpx.Response(404, json={"error": {"message": "Start history id too old"}})
        if "/messages/gm-fallback-1" in url:
            return httpx.Response(200, json=raw_msg)
        if "/messages" in url:
            attempts["messages_calls"] += 1
            if attempts["messages_calls"] == 1:
                return httpx.Response(429, headers={"Retry-After": "0"}, json={"error": {"message": "Rate limit"}})
            return httpx.Response(200, json={"messages": [{"id": "gm-fallback-1", "threadId": "th-fallback-1"}]})
        return httpx.Response(404)

    mock_client = httpx.Client(transport=httpx.MockTransport(handler))
    service = GmailIntegrationService(http_client=mock_client, backoff_base=0.0)
    app.dependency_overrides[get_gmail_service] = lambda: service

    try:
        state = client.get("/api/v1/integrations/gmail/connect").json()["state"]
        assert client.get(f"/api/v1/integrations/gmail/callback?code=c3&state={state}&format=json").status_code == 200

        # Seed an old history cursor to force 404 fallback
        conn = db_session.query(IntegrationConnection).filter_by(provider="gmail").one()
        conn.sync_cursor = "1"
        db_session.commit()

        res = client.post("/api/v1/integrations/gmail/sync")
        assert res.status_code == 200
        data = res.json()
        assert data["items_created"] == 1
        assert data["cursor_after"] == "22222"
        assert attempts["messages_calls"] == 2
    finally:
        app.dependency_overrides.pop(get_gmail_service, None)
        mock_client.close()

