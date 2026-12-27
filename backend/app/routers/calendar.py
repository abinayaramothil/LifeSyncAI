"""Google Calendar OAuth 2.0 and event synchronization router."""

from __future__ import annotations

import logging
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.integrations.base import IntegrationError
from app.integrations.google_calendar.service import GoogleCalendarIntegrationService
from app.schemas import IntegrationStatusOut, OAuthStartOut, SyncResultOut

logger = logging.getLogger("lifesync.routers.calendar")

router = APIRouter(prefix="/integrations/calendar", tags=["Google Calendar Integration"])


def get_calendar_service() -> GoogleCalendarIntegrationService:
    return GoogleCalendarIntegrationService()


@router.get("/status", response_model=IntegrationStatusOut)
def calendar_status(
    db: Session = Depends(get_db),
    service: GoogleCalendarIntegrationService = Depends(get_calendar_service),
) -> IntegrationStatusOut:
    return IntegrationStatusOut(**service.get_status(db))


@router.get("/connect", response_model=OAuthStartOut)
def calendar_connect(
    redirect: bool = Query(default=False),
    db: Session = Depends(get_db),
    service: GoogleCalendarIntegrationService = Depends(get_calendar_service),
):
    try:
        data = service.start_oauth(db)
    except IntegrationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    if redirect:
        return RedirectResponse(url=data["auth_url"], status_code=302)
    return OAuthStartOut(**data)


@router.get("/callback")
def calendar_callback(
    request: Request,
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
    response_format: str | None = Query(default=None, alias="format"),
    db: Session = Depends(get_db),
    service: GoogleCalendarIntegrationService = Depends(get_calendar_service),
):
    wants_json = (
        response_format == "json"
        or "application/json" in request.headers.get("accept", "").lower()
    )

    if error:
        friendly = f"Google Calendar authorization was cancelled or denied ({error})."
        if wants_json:
            raise HTTPException(status_code=400, detail=friendly)
        qs = urlencode({"integration": "calendar", "status": "error", "message": friendly})
        return RedirectResponse(url=f"{settings.FRONTEND_URL}/?{qs}", status_code=302)

    if not code or not state:
        detail = "Missing OAuth authorization code or state parameter."
        if wants_json:
            raise HTTPException(status_code=400, detail=detail)
        qs = urlencode({"integration": "calendar", "status": "error", "message": detail})
        return RedirectResponse(url=f"{settings.FRONTEND_URL}/?{qs}", status_code=302)

    try:
        conn = service.complete_oauth(db, code=code, state=state)
    except IntegrationError as exc:
        if wants_json:
            raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
        qs = urlencode({"integration": "calendar", "status": "error", "message": exc.message})
        return RedirectResponse(url=f"{settings.FRONTEND_URL}/?{qs}", status_code=302)

    if wants_json:
        return JSONResponse(
            content={
                "status": "connected",
                "provider": "calendar",
                "account_email": conn.external_account_id,
            }
        )

    qs = urlencode(
        {
            "integration": "calendar",
            "status": "connected",
            "account": conn.external_account_id or "",
        }
    )
    return RedirectResponse(url=f"{settings.FRONTEND_URL}/?{qs}", status_code=302)


@router.post("/sync", response_model=SyncResultOut)
def calendar_sync(
    max_events: int | None = Query(default=None, ge=1, le=250),
    db: Session = Depends(get_db),
    service: GoogleCalendarIntegrationService = Depends(get_calendar_service),
) -> SyncResultOut:
    try:
        result = service.sync(db, trigger="manual", max_events=max_events)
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
def calendar_disconnect(
    db: Session = Depends(get_db),
    service: GoogleCalendarIntegrationService = Depends(get_calendar_service),
) -> IntegrationStatusOut:
    try:
        status_data = service.disconnect(db)
    except IntegrationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return IntegrationStatusOut(**status_data)
