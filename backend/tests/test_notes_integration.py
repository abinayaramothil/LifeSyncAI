"""Automated tests for Module 3: Persistent Personal Notes CRUD, search, and restart durability."""

from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.integrations.notes.service import NotesIntegrationService
from app.models import Conversation, Note


def test_notes_crud_search_and_unified_inbox_sync(client):
    # Create a persistent markdown note
    create_res = client.post(
        "/api/v1/notes",
        json={
            "title": "Stage 2 Architecture Notes",
            "body": "## Priorities\n- [x] Gmail OAuth\n- [ ] Calendar Sync\n- [ ] WhatsApp Webhook",
            "is_markdown": True,
            "is_pinned": True,
        },
    )
    assert create_res.status_code == 201
    note = create_res.json()
    note_id = note["id"]
    conv_id = note["conversation_id"]
    assert note["title"] == "Stage 2 Architecture Notes"
    assert note["is_markdown"] is True
    assert note["is_pinned"] is True

    # Appears in unified inbox under Notes
    inbox_notes = client.get("/api/v1/conversations?source=notes").json()
    assert any(c["id"] == conv_id and c["title"] == "Stage 2 Architecture Notes" for c in inbox_notes)

    # Search notes by title and body content
    search_title = client.get("/api/v1/notes?q=Architecture").json()
    assert len(search_title) == 1
    assert search_title[0]["id"] == note_id

    search_body = client.get("/api/v1/notes?q=WhatsApp%20Webhook").json()
    assert len(search_body) == 1

    # Lookup by conversation_id (used by inline inbox editor)
    by_conv = client.get(f"/api/v1/notes/by-conversation/{conv_id}")
    assert by_conv.status_code == 200
    assert by_conv.json()["id"] == note_id

    # Edit note -> updates both Note and unified inbox Conversation/Message
    patch_res = client.patch(
        f"/api/v1/notes/{note_id}",
        json={
            "title": "Stage 2 Architecture Notes (Updated)",
            "body": "## Priorities\n- [x] Gmail OAuth\n- [x] Calendar Sync",
            "is_starred": True,
        },
    )
    assert patch_res.status_code == 200
    updated = patch_res.json()
    assert updated["title"] == "Stage 2 Architecture Notes (Updated)"
    assert updated["is_starred"] is True

    conv_detail = client.get(f"/api/v1/conversations/{conv_id}").json()
    assert conv_detail["title"] == "Stage 2 Architecture Notes (Updated)"
    assert conv_detail["is_starred"] is True
    assert "[x] Calendar Sync" in conv_detail["messages"][0]["body"]

    # Delete note -> removes both Note and linked Conversation
    del_res = client.delete(f"/api/v1/notes/{note_id}")
    assert del_res.status_code == 204
    assert client.get(f"/api/v1/notes/{note_id}").status_code == 404
    assert client.get(f"/api/v1/conversations/{conv_id}").status_code == 404


def test_notes_persist_across_database_restarts(tmp_path):
    """Verify notes remain available after closing and reopening the database engine."""
    db_file = tmp_path / "restart_persistence.db"
    db_url = f"sqlite:///{db_file.as_posix()}"

    # Session 1: initialize DB & create note
    engine1 = create_engine(db_url, connect_args={"check_same_thread": False}, future=True)
    Base.metadata.create_all(bind=engine1)
    Session1 = sessionmaker(bind=engine1, autocommit=False, autoflush=False)
    with Session1() as s1:
        service = NotesIntegrationService()
        created = service.create_note(
            s1,
            title="Survives Restart",
            body="Persistent note body stored on disk.",
        )
        created_id = created.id
        conv_id = created.conversation_id
    engine1.dispose()

    # Session 2: brand new engine simulating app restart
    engine2 = create_engine(db_url, connect_args={"check_same_thread": False}, future=True)
    Session2 = sessionmaker(bind=engine2, autocommit=False, autoflush=False)
    with Session2() as s2:
        reloaded = s2.query(Note).filter_by(id=created_id).one()
        assert reloaded.title == "Survives Restart"
        assert reloaded.body == "Persistent note body stored on disk."
        conv = s2.query(Conversation).filter_by(id=conv_id).one()
        assert conv.conversation_type == "note"
        assert len(conv.messages) == 1
    engine2.dispose()
