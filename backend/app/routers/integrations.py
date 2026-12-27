"""Unified integration status overview and synchronization history endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.integrations.gmail.service import GmailIntegrationService
from app.integrations.google_calendar.service import GoogleCalendarIntegrationService
from app.integrations.notes.service import NotesIntegrationService
from app.integrations.whatsapp.service import WhatsAppIntegrationService
from app.models import SyncRun
from app.schemas import IntegrationStatusOut, SyncRunOut

router = APIRouter(prefix="/integrations", tags=["Integrations"])


@router.get("", response_model=list[IntegrationStatusOut])
def list_integrations(db: Session = Depends(get_db)) -> list[IntegrationStatusOut]:
    return [
        IntegrationStatusOut(**GmailIntegrationService().get_status(db)),
        IntegrationStatusOut(**GoogleCalendarIntegrationService().get_status(db)),
        IntegrationStatusOut(**NotesIntegrationService().get_status(db)),
        IntegrationStatusOut(**WhatsAppIntegrationService().get_status(db)),
    ]


@router.get("/sync-runs", response_model=list[SyncRunOut])
def list_sync_runs(
    provider: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> list[SyncRunOut]:
    query = db.query(SyncRun)
    if provider:
        query = query.filter(SyncRun.provider == provider)
    runs = query.order_by(SyncRun.started_at.desc()).limit(limit).all()
    return [SyncRunOut.model_validate(run) for run in runs]
