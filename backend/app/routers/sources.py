"""Sources and inbox summary statistics endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from app.config import settings
from app.database import get_db
from app.models import Conversation, SourceAccount
from app.schemas import InboxStatsOut, SourceAccountOut

PLATFORM_ORDER = ["gmail", "whatsapp", "calendar", "telegram", "notes"]

router = APIRouter(tags=["Sources"])


def _platform_configured(platform: str) -> bool:
    if platform in ("gmail", "calendar"):
        return settings.google_oauth_configured
    if platform == "whatsapp":
        return settings.whatsapp_webhook_configured
    if platform == "notes":
        return True
    return False


@router.get("/sources", response_model=list[SourceAccountOut])
def list_sources(db: Session = Depends(get_db)) -> list[SourceAccountOut]:
    sources = (
        db.query(SourceAccount)
        .options(joinedload(SourceAccount.integration_connection))
        .all()
    )
    rows = (
        db.query(
            Conversation.source_account_id,
            func.count(Conversation.id),
            func.sum(Conversation.unread_count),
        )
        .filter(Conversation.is_archived.is_(False))
        .group_by(Conversation.source_account_id)
        .all()
    )
    counts = {row[0]: (int(row[1] or 0), int(row[2] or 0)) for row in rows}

    ordered = sorted(
        sources,
        key=lambda s: PLATFORM_ORDER.index(s.platform) if s.platform in PLATFORM_ORDER else 99,
    )
    result: list[SourceAccountOut] = []
    for s in ordered:
        conn = s.integration_connection
        effective_status = conn.status if conn is not None else (
            "connected" if s.platform == "notes" else s.status
        )
        effective_synced = (
            conn.last_synced_at
            if (conn is not None and conn.last_synced_at is not None)
            else s.last_synced_at
        )
        result.append(
            SourceAccountOut(
                id=s.id,
                platform=s.platform,  # type: ignore[arg-type]
                display_name=s.display_name,
                account_handle=conn.external_account_id if (conn and conn.external_account_id) else s.account_handle,
                status=effective_status,
                last_synced_at=effective_synced,
                conversation_count=counts.get(s.id, (0, 0))[0],
                unread_count=counts.get(s.id, (0, 0))[1],
                integration_status=effective_status,
                last_error=conn.last_error if conn is not None else None,
                is_configured=_platform_configured(s.platform),
            )
        )
    return result


@router.get("/stats", response_model=InboxStatsOut)
def inbox_stats(db: Session = Depends(get_db)) -> InboxStatsOut:
    active = db.query(Conversation).filter(Conversation.is_archived.is_(False))
    return InboxStatsOut(
        all_count=active.count(),
        unread_count=active.filter(Conversation.unread_count > 0).count(),
        starred_count=active.filter(Conversation.is_starred.is_(True)).count(),
        pinned_count=active.filter(Conversation.is_pinned.is_(True)).count(),
        archived_count=db.query(Conversation).filter(Conversation.is_archived.is_(True)).count(),
    )
