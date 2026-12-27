"""FastAPI entrypoint for LifeSync AI — Stage 2 Real Data Source Integrations."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.database import Base, SessionLocal, engine
from app.integrations.base import ensure_default_sources
from app.routers import (
    calendar,
    conversations,
    gmail,
    health,
    integrations,
    labels,
    notes,
    search,
    sources,
    whatsapp,
)
from app.seed import seed_database

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        if settings.AUTO_SEED:
            seed_database(db)
        ensure_default_sources(db)
    finally:
        db.close()
    yield


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description=(
        "LifeSync AI — Stage 2 Real Data Source Integrations API. "
        "Extends the Stage 1 unified inbox with real Gmail, Google Calendar, "
        "persistent Personal Notes, and WhatsApp Business Cloud API integrations."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

API_PREFIX = "/api/v1"
app.include_router(health.router, prefix=API_PREFIX)
app.include_router(sources.router, prefix=API_PREFIX)
app.include_router(labels.router, prefix=API_PREFIX)
app.include_router(conversations.router, prefix=API_PREFIX)
app.include_router(search.router, prefix=API_PREFIX)
app.include_router(integrations.router, prefix=API_PREFIX)
app.include_router(gmail.router, prefix=API_PREFIX)
app.include_router(calendar.router, prefix=API_PREFIX)
app.include_router(notes.router, prefix=API_PREFIX)
app.include_router(whatsapp.router, prefix=API_PREFIX)


@app.get("/")
def root() -> dict[str, str]:
    return {
        "service": settings.APP_NAME,
        "stage": f"Stage {settings.CURRENT_STAGE}: {settings.STAGE_NAME}",
        "docs": "/docs",
        "health": f"{API_PREFIX}/health",
    }
