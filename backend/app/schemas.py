"""Pydantic v2 request and response schemas for Stage 1 & Stage 2 REST APIs."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

PlatformType = Literal["gmail", "whatsapp", "calendar", "telegram", "notes"]
ConversationKind = Literal["email", "chat", "event", "note"]
MessageDirection = Literal["inbound", "outbound", "system"]
IntegrationStatusType = Literal[
    "connected",
    "not_connected",
    "syncing",
    "auth_required",
    "sync_failed",
    "sample",
]


class HealthOut(BaseModel):
    status: str
    service: str
    version: str
    stage: int
    stage_name: str
    database: str
    conversation_count: int
    message_count: int


class SourceAccountOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    platform: PlatformType
    display_name: str
    account_handle: str
    status: str
    last_synced_at: datetime | None = None
    conversation_count: int = 0
    unread_count: int = 0
    # Stage 2 optional enrichment (backward-compatible with Stage 1)
    integration_status: str | None = None
    last_error: str | None = None
    is_configured: bool | None = None


class LabelBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)
    color: str = Field(default="#6366f1", pattern=r"^#[0-9a-fA-F]{6}$")


class LabelCreate(LabelBase):
    pass


class LabelOut(BaseModel):
    id: str
    name: str
    color: str
    conversation_count: int = 0


class Participant(BaseModel):
    name: str
    handle: str
    role: str | None = None


class MessageCreate(BaseModel):
    sender_name: str = Field(default="Haripriya M", min_length=1, max_length=150)
    sender_handle: str = Field(default="you@lifesync.local", min_length=1, max_length=255)
    direction: MessageDirection = "outbound"
    subject: str | None = Field(default=None, max_length=255)
    body: str = Field(..., min_length=1)
    metadata: dict[str, Any] = Field(default_factory=dict)


class MessageOut(BaseModel):
    id: str
    conversation_id: str
    external_message_id: str | None = None
    sender_name: str
    sender_handle: str
    direction: MessageDirection
    subject: str | None = None
    body: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    is_read: bool
    sent_at: datetime
    created_at: datetime


class ConversationSummaryOut(BaseModel):
    id: str
    source_account_id: str
    platform: PlatformType
    source_display_name: str
    external_thread_id: str | None = None
    title: str
    subtitle: str | None = None
    snippet: str
    conversation_type: ConversationKind
    participants: list[dict[str, Any]]
    metadata: dict[str, Any]
    unread_count: int
    is_pinned: bool
    is_starred: bool
    is_archived: bool
    message_count: int
    labels: list[LabelOut]
    last_message_at: datetime
    created_at: datetime
    updated_at: datetime


class ConversationDetailOut(ConversationSummaryOut):
    messages: list[MessageOut]


class ConversationCreate(BaseModel):
    platform: PlatformType
    title: str = Field(..., min_length=1, max_length=255)
    subtitle: str | None = Field(default=None, max_length=255)
    conversation_type: ConversationKind | None = None
    sender_name: str = Field(default="Haripriya M", min_length=1, max_length=150)
    sender_handle: str = Field(default="you@lifesync.local", min_length=1, max_length=255)
    direction: MessageDirection = "outbound"
    subject: str | None = Field(default=None, max_length=255)
    body: str = Field(..., min_length=1)
    participants: list[dict[str, Any]] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
    label_ids: list[str] = Field(default_factory=list)
    is_pinned: bool = False
    is_starred: bool = False


class ConversationUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    is_pinned: bool | None = None
    is_starred: bool | None = None
    is_archived: bool | None = None
    mark_read: bool | None = None
    unread_count: int | None = Field(default=None, ge=0)
    label_ids: list[str] | None = None


class SearchMatchOut(BaseModel):
    conversation: ConversationSummaryOut
    matched_in: list[str]
    matched_message: MessageOut | None = None


class SearchResponseOut(BaseModel):
    query: str
    total: int
    results: list[SearchMatchOut]


class InboxStatsOut(BaseModel):
    all_count: int
    unread_count: int
    starred_count: int
    pinned_count: int
    archived_count: int


# ==============================================================================
# Stage 2 Integration Schemas
# ==============================================================================


class IntegrationStatusOut(BaseModel):
    provider: str
    platform: PlatformType
    display_name: str
    status: str
    is_configured: bool
    supports_oauth: bool = False
    supports_sync: bool = False
    account_email: str | None = None
    account_name: str | None = None
    scopes: list[str] = Field(default_factory=list)
    last_synced_at: datetime | None = None
    last_error: str | None = None
    has_cursor: bool = False
    config_hint: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class OAuthStartOut(BaseModel):
    provider: str
    auth_url: str
    state: str
    scopes: list[str] = Field(default_factory=list)


class SyncResultOut(BaseModel):
    provider: str
    status: str
    items_fetched: int = 0
    items_created: int = 0
    items_updated: int = 0
    items_skipped: int = 0
    cursor_before: str | None = None
    cursor_after: str | None = None
    synced_at: datetime
    message: str = ""
    sync_run_id: str | None = None


class SyncRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    provider: str
    trigger: str
    status: str
    items_fetched: int
    items_created: int
    items_updated: int
    items_skipped: int
    cursor_before: str | None = None
    cursor_after: str | None = None
    error_message: str | None = None
    started_at: datetime
    completed_at: datetime | None = None


class NoteCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    body: str = Field(..., min_length=1)
    is_markdown: bool = True
    is_pinned: bool = False
    is_starred: bool = False
    label_ids: list[str] = Field(default_factory=list)


class NoteUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    body: str | None = Field(default=None, min_length=1)
    is_markdown: bool | None = None
    is_pinned: bool | None = None
    is_starred: bool | None = None
    label_ids: list[str] | None = None


class NoteOut(BaseModel):
    id: str
    conversation_id: str
    title: str
    body: str
    is_markdown: bool
    is_pinned: bool
    is_starred: bool
    labels: list[LabelOut] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class WhatsAppWebhookResultOut(BaseModel):
    status: str
    received: int = 0
    processed: int = 0
    duplicates: int = 0
    ignored: int = 0
    conversation_ids: list[str] = Field(default_factory=list)
