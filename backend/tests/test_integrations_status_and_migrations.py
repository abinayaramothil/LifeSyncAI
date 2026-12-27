"""Tests for unified integration status APIs, sync runs, and non-destructive Alembic migrations."""

from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect

from app.config import settings


def test_unified_integrations_status_endpoint(client, monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "")
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_SECRET", "")
    monkeypatch.setattr(settings, "WHATSAPP_VERIFY_TOKEN", "")
    monkeypatch.setattr(settings, "WHATSAPP_ACCESS_TOKEN", "")
    monkeypatch.setattr(settings, "WHATSAPP_PHONE_NUMBER_ID", "")

    res = client.get("/api/v1/integrations")
    assert res.status_code == 200
    items = res.json()
    providers = [i["provider"] for i in items]
    assert providers == ["gmail", "calendar", "notes", "whatsapp"]

    by_provider = {i["provider"]: i for i in items}
    assert by_provider["notes"]["status"] == "connected"
    assert by_provider["gmail"]["status"] == "not_connected"
    assert by_provider["calendar"]["status"] == "not_connected"
    assert by_provider["whatsapp"]["status"] == "not_connected"

    runs = client.get("/api/v1/integrations/sync-runs")
    assert runs.status_code == 200
    assert isinstance(runs.json(), list)


def test_alembic_upgrade_head_on_clean_sqlite_db(tmp_path, monkeypatch):
    """Verify Alembic migrations run cleanly from baseline -> Stage 2 on SQLite."""
    db_file = tmp_path / "alembic_test.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setattr(settings, "DATABASE_URL", db_url)

    backend_dir = Path(__file__).resolve().parent.parent
    alembic_cfg = Config(str(backend_dir / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", db_url)

    command.upgrade(alembic_cfg, "head")

    engine = create_engine(db_url)
    tables = set(inspect(engine).get_table_names())
    engine.dispose()

    expected = {
        "source_accounts",
        "labels",
        "conversations",
        "conversation_labels",
        "messages",
        "integration_connections",
        "oauth_states",
        "sync_runs",
        "notes",
        "webhook_events",
    }
    assert expected.issubset(tables)
