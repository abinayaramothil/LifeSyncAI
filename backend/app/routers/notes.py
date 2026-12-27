"""Persistent Personal Notes CRUD and search endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.integrations.notes.service import NotesIntegrationService
from app.models import Conversation, Note
from app.schemas import IntegrationStatusOut, NoteCreate, NoteOut, NoteUpdate
from app.serializers import serialize_label

router = APIRouter(prefix="/notes", tags=["Personal Notes"])


def _serialize_note(note: Note) -> NoteOut:
    labels = []
    if note.conversation is not None and note.conversation.labels:
        labels = [
            serialize_label(lbl)
            for lbl in sorted(note.conversation.labels, key=lambda l: l.name.lower())
        ]
    return NoteOut(
        id=note.id,
        conversation_id=note.conversation_id,
        title=note.title,
        body=note.body,
        is_markdown=note.is_markdown,
        is_pinned=note.is_pinned,
        is_starred=note.is_starred,
        labels=labels,
        created_at=note.created_at,
        updated_at=note.updated_at,
    )


@router.get("/status", response_model=IntegrationStatusOut)
def notes_status(db: Session = Depends(get_db)) -> IntegrationStatusOut:
    return IntegrationStatusOut(**NotesIntegrationService().get_status(db))


@router.get("", response_model=list[NoteOut])
def list_notes(
    q: str | None = Query(default=None, max_length=200),
    db: Session = Depends(get_db),
) -> list[NoteOut]:
    service = NotesIntegrationService()
    return [_serialize_note(n) for n in service.list_notes(db, q=q)]


@router.post("", response_model=NoteOut, status_code=status.HTTP_201_CREATED)
def create_note(
    payload: NoteCreate,
    db: Session = Depends(get_db),
) -> NoteOut:
    service = NotesIntegrationService()
    note = service.create_note(
        db,
        title=payload.title,
        body=payload.body,
        is_markdown=payload.is_markdown,
        is_pinned=payload.is_pinned,
        is_starred=payload.is_starred,
        label_ids=payload.label_ids,
    )
    return _serialize_note(note)


@router.get("/by-conversation/{conversation_id}", response_model=NoteOut)
def get_note_by_conversation(
    conversation_id: str,
    db: Session = Depends(get_db),
) -> NoteOut:
    service = NotesIntegrationService()
    note = service.get_note_by_conversation(db, conversation_id)
    if note is None:
        # Support seamlessly loading Stage 1 note conversations if edited
        conv = (
            db.query(Conversation)
            .filter(
                Conversation.id == conversation_id,
                Conversation.conversation_type == "note",
            )
            .first()
        )
        if conv is None:
            raise HTTPException(status_code=404, detail="Note not found.")
        body = conv.messages[0].body if conv.messages else conv.snippet
        note = Note(
            conversation_id=conv.id,
            title=conv.title,
            body=body,
            is_markdown=True,
            is_pinned=conv.is_pinned,
            is_starred=conv.is_starred,
            created_at=conv.created_at,
            updated_at=conv.updated_at,
        )
        db.add(note)
        db.commit()
        note = service.get_note(db, note.id) or note
    return _serialize_note(note)


@router.get("/{note_id}", response_model=NoteOut)
def get_note(note_id: str, db: Session = Depends(get_db)) -> NoteOut:
    note = NotesIntegrationService().get_note(db, note_id)
    if note is None:
        raise HTTPException(status_code=404, detail="Note not found.")
    return _serialize_note(note)


@router.patch("/{note_id}", response_model=NoteOut)
def update_note(
    note_id: str,
    payload: NoteUpdate,
    db: Session = Depends(get_db),
) -> NoteOut:
    service = NotesIntegrationService()
    note = service.get_note(db, note_id)
    if note is None:
        raise HTTPException(status_code=404, detail="Note not found.")
    updated = service.update_note(
        db,
        note,
        title=payload.title,
        body=payload.body,
        is_markdown=payload.is_markdown,
        is_pinned=payload.is_pinned,
        is_starred=payload.is_starred,
        label_ids=payload.label_ids,
    )
    return _serialize_note(updated)


@router.delete("/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_note(note_id: str, db: Session = Depends(get_db)) -> None:
    service = NotesIntegrationService()
    note = service.get_note(db, note_id)
    if note is None:
        raise HTTPException(status_code=404, detail="Note not found.")
    service.delete_note(db, note)
