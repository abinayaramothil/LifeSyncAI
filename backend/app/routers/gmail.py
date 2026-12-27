"""Gmail OAuth 2.0 and email synchronization router."""

from __future__ import annotations

import logging
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.integrations.base import IntegrationError
from app.integrations.gmail.service import GmailIntegrationService
from app.schemas import IntegrationStatusOut, OAuthStartOut, SyncResultOut

logger = logging.getLogger("lifesync.routers.gmail")

router = APIRouter(prefix="/integrations/gmail", tags=["Gmail Integration"])


def get_gmail_service() -> GmailIntegrationService:
    return GmailIntegrationService()


@router.get("/status", response_model=IntegrationStatusOut)
def gmail_status(
    db: Session = Depends(get_db),
    service: GmailIntegrationService = Depends(get_gmail_service),
) -> IntegrationStatusOut:
    return IntegrationStatusOut(**service.get_status(db))


@router.get("/connect", response_model=OAuthStartOut)
def gmail_connect(
    redirect: bool = Query(default=False, description="If true, HTTP 302 redirect to Google consent screen"),
    db: Session = Depends(get_db),
    service: GmailIntegrationService = Depends(get_gmail_service),
):
    try:
        data = service.start_oauth(db)
    except IntegrationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    if redirect:
        return RedirectResponse(url=data["auth_url"], status_code=302)
    return OAuthStartOut(**data)


@router.get("/callback")
def gmail_callback(
    request: Request,
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
    response_format: str | None = Query(default=None, alias="format"),
    db: Session = Depends(get_db),
    service: GmailIntegrationService = Depends(get_gmail_service),
):
    wants_json = (
        response_format == "json"
        or "application/json" in request.headers.get("accept", "").lower()
    )

    if error:
        friendly = f"Google OAuth authorization was cancelled or denied ({error})."
        logger.warning("Gmail OAuth callback error=%s", error)
        if wants_json:
            raise HTTPException(status_code=400, detail=friendly)
        qs = urlencode({"integration": "gmail", "status": "error", "message": friendly})
        return RedirectResponse(url=f"{settings.FRONTEND_URL}/?{qs}", status_code=302)

    if not code or not state:
        detail = "Missing OAuth authorization code or state parameter."
        if wants_json:
            raise HTTPException(status_code=400, detail=detail)
        qs = urlencode({"integration": "gmail", "status": "error", "message": detail})
        return RedirectResponse(url=f"{settings.FRONTEND_URL}/?{qs}", status_code=302)

    try:
        conn = service.complete_oauth(db, code=code, state=state)
    except IntegrationError as exc:
        if wants_json:
            raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
        qs = urlencode({"integration": "gmail", "status": "error", "message": exc.message})
        return RedirectResponse(url=f"{settings.FRONTEND_URL}/?{qs}", status_code=302)

    if wants_json:
        return JSONResponse(
            content={
                "status": "connected",
                "provider": "gmail",
                "account_email": conn.external_account_id,
            }
        )

    qs = urlencode(
        {
            "integration": "gmail",
            "status": "connected",
            "account": conn.external_account_id or "",
        }
    )
    return RedirectResponse(url=f"{settings.FRONTEND_URL}/?{qs}", status_code=302)


@router.post("/sync", response_model=SyncResultOut)
def gmail_sync(
    max_messages: int | None = Query(default=None, ge=1, le=200),
    db: Session = Depends(get_db),
    service: GmailIntegrationService = Depends(get_gmail_service),
) -> SyncResultOut:
    try:
        result = service.sync(db, trigger="manual", max_messages=max_messages)
    except IntegrationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    return SyncResultOut(
        provider=result.provider,
        status=result.status,
        items_fetched=result.items_fetched,
        items_created=result.items_created,
        items_updated=result.items_updated,
        items_skipped=result.items_skipped,
        cursor_before=result.cursor_before,
        cursor_after=result.cursor_after,
        synced_at=result.synced_at,
        message=result.message,
        sync_run_id=result.sync_run_id,
    )


@router.post("/disconnect", response_model=IntegrationStatusOut)
def gmail_disconnect(
    db: Session = Depends(get_db),
    service: GmailIntegrationService = Depends(get_gmail_service),
) -> IntegrationStatusOut:
    try:
        status_data = service.disconnect(db)
    except IntegrationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return IntegrationStatusOut(**status_data)
