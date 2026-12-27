"""Database-backed Personal Notes service synchronized with the unified inbox."""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from app.integrations.base import (
    IntegrationStatus,
    ensure_integration_connection,
    ensure_source_account,
    make_snippet,
)
from app.models import Conversation, Label, Message, Note, utcnow

logger = logging.getLogger("lifesync.integrations.notes.service")


class NotesIntegrationService:
    """Real persistent CRUD and search for Personal Notes stored in SQLite/PostgreSQL."""

    provider = "notes"
    platform = "notes"

    def get_status(self, db: Session) -> dict[str, Any]:
        conn = ensure_integration_connection(db, self.provider, platform=self.platform)
        source = ensure_source_account(db, self.platform)
        note_count = db.query(Note).count()
        total_note_convs = (
            db.query(Conversation)
            .filter(
                Conversation.source_account_id == source.id,
                Conversation.is_archived.is_(False),
            )
            .count()
        )
        conn.status = IntegrationStatus.CONNECTED.value
        source.status = IntegrationStatus.CONNECTED.value
        db.commit()
        return {
            "provider": self.provider,
            "platform": self.platform,
            "display_name": "Personal Notes",
            "status": IntegrationStatus.CONNECTED.value,
            "is_configured": True,
            "supports_oauth": False,
            "supports_sync": False,
            "account_email": "Local Personal Vault",
            "account_name": "Persistent Database Vault",
            "scopes": ["local.read_write"],
            "last_synced_at": conn.last_synced_at or source.last_synced_at,
            "last_error": None,
            "has_cursor": False,
            "config_hint": None,
            "details": {
                "note_count": note_count,
                "inbox_note_count": total_note_convs,
                "storage": "database",
            },
        }

    def list_notes(self, db: Session, *, q: str | None = None) -> list[Note]:
        query = db.query(Note).options(
            joinedload(Note.conversation).joinedload(Conversation.labels)
        )
        if q and q.strip():
            pattern = f"%{q.strip()}%"
            query = query.filter(
                or_(
                    Note.title.ilike(pattern),
                    Note.body.ilike(pattern),
                )
            )
        notes = query.order_by(Note.is_pinned.desc(), Note.updated_at.desc()).all()
        # Deduplicate rows from joinedload on labels
        seen: set[str] = set()
        unique: list[Note] = []
        for note in notes:
            if note.id not in seen:
                seen.add(note.id)
                unique.append(note)
        return unique

    def get_note(self, db: Session, note_id: str) -> Note | None:
        return (
            db.query(Note)
            .options(joinedload(Note.conversation).joinedload(Conversation.labels))
            .filter(Note.id == note_id)
            .first()
        )

    def get_note_by_conversation(self, db: Session, conversation_id: str) -> Note | None:
        return (
            db.query(Note)
            .options(joinedload(Note.conversation).joinedload(Conversation.labels))
            .filter(Note.conversation_id == conversation_id)
            .first()
        )

    def create_note(
        self,
        db: Session,
        *,
        title: str,
        body: str,
        is_markdown: bool = True,
        is_pinned: bool = False,
        is_starred: bool = False,
        label_ids: list[str] | None = None,
    ) -> Note:
        source = ensure_source_account(db, self.platform)
        conn = ensure_integration_connection(db, self.provider, platform=self.platform)
        now = utcnow()
        clean_title = title.strip()
        clean_body = body.strip()

        labels: list[Label] = []
        if label_ids:
            labels = db.query(Label).filter(Label.id.in_(label_ids)).all()

        conv = Conversation(
            source_account_id=source.id,
            title=clean_title,
            subtitle="Personal Note · Markdown" if is_markdown else "Personal Note",
            snippet=make_snippet(clean_body),
            conversation_type="note",
            participants=[{"name": "You", "handle": "notes@lifesync.local", "role": "Author"}],
            extra_metadata={
                "origin": "personal_notes_db",
                "source_channel": "LifeSync Notes",
                "is_markdown": is_markdown,
            },
            unread_count=0,
            is_pinned=is_pinned,
            is_starred=is_starred,
            is_archived=False,
            last_message_at=now,
            created_at=now,
            updated_at=now,
            labels=labels,
        )
        db.add(conv)
        db.flush()

        note = Note(
            conversation_id=conv.id,
            title=clean_title,
            body=clean_body,
            is_markdown=is_markdown,
            is_pinned=is_pinned,
            is_starred=is_starred,
            created_at=now,
            updated_at=now,
        )
        db.add(note)
        db.flush()

        conv.external_thread_id = f"note:{note.id}"
        conv.extra_metadata = {**conv.extra_metadata, "note_id": note.id}

        msg = Message(
            conversation_id=conv.id,
            external_message_id=f"note-body:{note.id}",
            sender_name="You",
            sender_handle="notes@lifesync.local",
            direction="outbound",
            subject=clean_title,
            body=clean_body,
            extra_metadata={
                "origin": "personal_notes_db",
                "note_id": note.id,
                "format": "markdown" if is_markdown else "text",
            },
            is_read=True,
            sent_at=now,
            created_at=now,
        )
        db.add(msg)

        conn.last_synced_at = now
        conn.status = IntegrationStatus.CONNECTED.value
        source.last_synced_at = now
        source.status = IntegrationStatus.CONNECTED.value

        db.commit()
        logger.info("Created persistent note id=%s conversation_id=%s", note.id, conv.id)
        return self.get_note(db, note.id) or note

    def update_note(
        self,
        db: Session,
        note: Note,
        *,
        title: str | None = None,
        body: str | None = None,
        is_markdown: bool | None = None,
        is_pinned: bool | None = None,
        is_starred: bool | None = None,
        label_ids: list[str] | None = None,
    ) -> Note:
        now = utcnow()
        conv = db.query(Conversation).filter(Conversation.id == note.conversation_id).first()

        if title is not None:
            note.title = title.strip()
            if conv is not None:
                conv.title = note.title
        if body is not None:
            note.body = body.strip()
            if conv is not None:
                conv.snippet = make_snippet(note.body)
        if is_markdown is not None:
            note.is_markdown = is_markdown
            if conv is not None:
                conv.subtitle = "Personal Note · Markdown" if is_markdown else "Personal Note"
                meta = dict(conv.extra_metadata or {})
                meta["is_markdown"] = is_markdown
                conv.extra_metadata = meta
        if is_pinned is not None:
            note.is_pinned = is_pinned
            if conv is not None:
                conv.is_pinned = is_pinned
        if is_starred is not None:
            note.is_starred = is_starred
            if conv is not None:
                conv.is_starred = is_starred
        if label_ids is not None and conv is not None:
            conv.labels = db.query(Label).filter(Label.id.in_(label_ids)).all()

        note.updated_at = now
        if conv is not None:
            conv.last_message_at = now
            conv.updated_at = now
            primary_msg = (
                db.query(Message)
                .filter(Message.conversation_id == conv.id)
                .order_by(Message.sent_at.asc())
                .first()
            )
            if primary_msg is not None:
                primary_msg.subject = note.title
                primary_msg.body = note.body
                primary_msg.sent_at = now
                m_meta = dict(primary_msg.extra_metadata or {})
                m_meta["format"] = "markdown" if note.is_markdown else "text"
                m_meta["updated_at"] = now.isoformat()
                primary_msg.extra_metadata = m_meta

        conn = ensure_integration_connection(db, self.provider, platform=self.platform)
        conn.last_synced_at = now
        if conn.source_account is not None:
            conn.source_account.last_synced_at = now

        db.commit()
        logger.info("Updated persistent note id=%s", note.id)
        return self.get_note(db, note.id) or note

    def delete_note(self, db: Session, note: Note) -> None:
        conv = db.query(Conversation).filter(Conversation.id == note.conversation_id).first()
        note_id = note.id
        if conv is not None:
            # Cascade deletes Note + Messages cleanly
            db.delete(conv)
        else:
            db.delete(note)
        db.commit()
        logger.info("Deleted persistent note id=%s", note_id)
