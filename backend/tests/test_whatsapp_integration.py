"""Automated tests for Module 4: WhatsApp Business Cloud API webhook & signature verification."""

from __future__ import annotations

import hashlib
import hmac
import json

from app.config import settings
from app.models import Conversation, Message, WebhookEvent


def _sign_payload(body_bytes: bytes, secret: str) -> str:
    digest = hmac.new(secret.encode("utf-8"), body_bytes, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def _sample_whatsapp_webhook(
    *,
    wamid: str = "wamid.HBgMOTE5ODQwMDEyMzQ1FQIAERgSMzQ1",
    sender_wa_id: str = "919840122334",
    sender_name: str = "Abdiel J",
    text: str = "Forwarded: Lab demo moved to Friday 3 PM.",
    timestamp: str = "1766810400",
    forwarded: bool = True,
) -> dict:
    msg: dict = {
        "from": sender_wa_id,
        "id": wamid,
        "timestamp": timestamp,
        "type": "text",
        "text": {"body": text},
    }
    if forwarded:
        msg["context"] = {"forwarded": True}

    return {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "WHATSAPP_BUSINESS_ACCOUNT_ID",
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "messaging_product": "whatsapp",
                            "metadata": {
                                "display_phone_number": "15550001234",
                                "phone_number_id": "10987654321",
                            },
                            "contacts": [
                                {
                                    "profile": {"name": sender_name},
                                    "wa_id": sender_wa_id,
                                }
                            ],
                            "messages": [msg],
                        },
                    }
                ],
            }
        ],
    }


def test_whatsapp_status_reflects_missing_and_configured_credentials(client, monkeypatch):
    monkeypatch.setattr(settings, "WHATSAPP_VERIFY_TOKEN", "")
    monkeypatch.setattr(settings, "WHATSAPP_ACCESS_TOKEN", "")
    monkeypatch.setattr(settings, "WHATSAPP_PHONE_NUMBER_ID", "")
    monkeypatch.setattr(settings, "WHATSAPP_APP_SECRET", "")

    unconfigured = client.get("/api/v1/integrations/whatsapp/status")
    assert unconfigured.status_code == 200
    body = unconfigured.json()
    assert body["status"] == "not_connected"
    assert body["is_configured"] is False
    assert "WHATSAPP_VERIFY_TOKEN" in (body["config_hint"] or "")

    monkeypatch.setattr(settings, "WHATSAPP_VERIFY_TOKEN", "verify-secret")
    monkeypatch.setattr(settings, "WHATSAPP_ACCESS_TOKEN", "EAAG-test-token")
    monkeypatch.setattr(settings, "WHATSAPP_PHONE_NUMBER_ID", "10987654321")
    monkeypatch.setattr(settings, "WHATSAPP_APP_SECRET", "meta-app-secret")

    configured = client.get("/api/v1/integrations/whatsapp/status")
    assert configured.status_code == 200
    cbody = configured.json()
    assert cbody["status"] == "connected"
    assert cbody["is_configured"] is True
    # Ensure secrets are NEVER leaked in API responses
    raw_str = json.dumps(cbody)
    assert "verify-secret" not in raw_str
    assert "EAAG-test-token" not in raw_str
    assert "meta-app-secret" not in raw_str


def test_whatsapp_webhook_verification_handshake(client, monkeypatch):
    monkeypatch.setattr(settings, "WHATSAPP_VERIFY_TOKEN", "")
    not_cfg = client.get(
        "/api/v1/integrations/whatsapp/webhook?hub.mode=subscribe&hub.verify_token=x&hub.challenge=12345"
    )
    assert not_cfg.status_code == 400

    monkeypatch.setattr(settings, "WHATSAPP_VERIFY_TOKEN", "my-verify-token")

    bad_tok = client.get(
        "/api/v1/integrations/whatsapp/webhook?hub.mode=subscribe&hub.verify_token=wrong&hub.challenge=12345"
    )
    assert bad_tok.status_code == 403

    good = client.get(
        "/api/v1/integrations/whatsapp/webhook?hub.mode=subscribe&hub.verify_token=my-verify-token&hub.challenge=challenge_9876"
    )
    assert good.status_code == 200
    assert good.text == "challenge_9876"


def test_whatsapp_signature_parsing_storage_and_duplicate_detection(client, db_session, monkeypatch):
    secret = "super-secret-meta-app-key"
    monkeypatch.setattr(settings, "WHATSAPP_VERIFY_TOKEN", "tok")
    monkeypatch.setattr(settings, "WHATSAPP_ACCESS_TOKEN", "access")
    monkeypatch.setattr(settings, "WHATSAPP_PHONE_NUMBER_ID", "10987654321")
    monkeypatch.setattr(settings, "WHATSAPP_APP_SECRET", secret)

    payload = _sample_whatsapp_webhook()
    raw_bytes = json.dumps(payload).encode("utf-8")

    # Missing or invalid signature rejected when WHATSAPP_APP_SECRET is set
    no_sig = client.post(
        "/api/v1/integrations/whatsapp/webhook",
        content=raw_bytes,
        headers={"Content-Type": "application/json"},
    )
    assert no_sig.status_code == 403

    bad_sig = client.post(
        "/api/v1/integrations/whatsapp/webhook",
        content=raw_bytes,
        headers={
            "Content-Type": "application/json",
            "X-Hub-Signature-256": "sha256=deadbeef",
        },
    )
    assert bad_sig.status_code == 403

    # Valid signature processes and persists incoming message
    valid_sig = _sign_payload(raw_bytes, secret)
    res1 = client.post(
        "/api/v1/integrations/whatsapp/webhook",
        content=raw_bytes,
        headers={
            "Content-Type": "application/json",
            "X-Hub-Signature-256": valid_sig,
        },
    )
    assert res1.status_code == 200
    d1 = res1.json()
    assert d1["received"] == 1
    assert d1["processed"] == 1
    assert d1["duplicates"] == 0
    assert len(d1["conversation_ids"]) == 1

    # Verify DB storage & unified inbox visibility
    conv = db_session.query(Conversation).filter_by(external_thread_id="wa:919840122334").one()
    assert conv.title == "Abdiel J"
    assert conv.conversation_type == "chat"
    assert conv.unread_count == 1
    assert len(conv.messages) == 1
    msg = conv.messages[0]
    assert msg.external_message_id == "wamid.HBgMOTE5ODQwMDEyMzQ1FQIAERgSMzQ1"
    assert msg.extra_metadata["forwarded"] is True
    assert "Lab demo moved to Friday 3 PM." in msg.body

    wa_inbox = client.get("/api/v1/conversations?source=whatsapp").json()
    assert any(c["id"] == conv.id for c in wa_inbox)

    # Replay exact same webhook -> duplicate detected, 0 new messages inserted
    res2 = client.post(
        "/api/v1/integrations/whatsapp/webhook",
        content=raw_bytes,
        headers={
            "Content-Type": "application/json",
            "X-Hub-Signature-256": valid_sig,
        },
    )
    assert res2.status_code == 200
    d2 = res2.json()
    assert d2["processed"] == 0
    assert d2["duplicates"] == 1
    assert db_session.query(Message).filter_by(external_message_id=msg.external_message_id).count() == 1
    assert db_session.query(WebhookEvent).filter_by(external_event_id=msg.external_message_id).count() == 1
