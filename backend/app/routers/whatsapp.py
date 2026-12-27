"""WhatsApp Business Cloud API status and webhook endpoints."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.integrations.base import IntegrationError
from app.integrations.whatsapp.service import WhatsAppIntegrationService
from app.integrations.whatsapp.webhook import (
    validate_webhook_signature,
    verify_webhook_subscription,
)
from app.schemas import IntegrationStatusOut, WhatsAppWebhookResultOut

router = APIRouter(prefix="/integrations/whatsapp", tags=["WhatsApp Business Integration"])


@router.get("/status", response_model=IntegrationStatusOut)
def whatsapp_status(db: Session = Depends(get_db)) -> IntegrationStatusOut:
    return IntegrationStatusOut(**WhatsAppIntegrationService().get_status(db))


@router.get("/webhook", response_class=PlainTextResponse)
def whatsapp_webhook_verify(
    hub_mode: str | None = Query(default=None, alias="hub.mode"),
    hub_verify_token: str | None = Query(default=None, alias="hub.verify_token"),
    hub_challenge: str | None = Query(default=None, alias="hub.challenge"),
) -> PlainTextResponse:
    try:
        challenge = verify_webhook_subscription(
            mode=hub_mode,
            verify_token=hub_verify_token,
            challenge=hub_challenge,
        )
    except IntegrationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return PlainTextResponse(content=challenge, status_code=200)


@router.post("/webhook", response_model=WhatsAppWebhookResultOut)
async def whatsapp_webhook_receive(
    request: Request,
    x_hub_signature_256: str | None = Header(default=None, alias="X-Hub-Signature-256"),
    db: Session = Depends(get_db),
) -> WhatsAppWebhookResultOut:
    raw_bytes = await request.body()

    try:
        validate_webhook_signature(raw_bytes, x_hub_signature_256)
    except IntegrationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    try:
        payload = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail="Invalid JSON webhook payload.") from exc

    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Webhook payload must be a JSON object.")

    result = WhatsAppIntegrationService().process_incoming_webhook(db, payload, raw_bytes)
    return WhatsAppWebhookResultOut(**result)
