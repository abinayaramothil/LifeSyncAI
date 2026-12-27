"""Stage 2 integrations schema (non-destructive extension).

Revision ID: 0002_stage2_integrations
Revises: 0001_stage1_baseline
Create Date: 2026-12-27
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0002_stage2_integrations"
down_revision = "0001_stage1_baseline"
branch_labels = None
depends_on = None

JsonType = sa.JSON().with_variant(JSONB(), "postgresql")


def _table_exists(name: str) -> bool:
    inspector = sa.inspect(op.get_bind())
    return name in inspector.get_table_names()


def _index_exists(table: str, index_name: str) -> bool:
    inspector = sa.inspect(op.get_bind())
    return any(idx["name"] == index_name for idx in inspector.get_indexes(table))


def upgrade() -> None:
    # Add deduplication indexes on existing Stage 1 tables without altering data
    if not _index_exists("conversations", "uq_conversations_source_external_thread"):
        op.create_index(
            "uq_conversations_source_external_thread",
            "conversations",
            ["source_account_id", "external_thread_id"],
            unique=True,
        )

    if not _index_exists("messages", "idx_messages_external_id"):
        op.create_index("idx_messages_external_id", "messages", ["external_message_id"])

    if not _index_exists("messages", "uq_messages_conversation_external_id"):
        op.create_index(
            "uq_messages_conversation_external_id",
            "messages",
            ["conversation_id", "external_message_id"],
            unique=True,
        )

    if not _table_exists("integration_connections"):
        op.create_table(
            "integration_connections",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column(
                "source_account_id",
                sa.String(36),
                sa.ForeignKey("source_accounts.id", ondelete="CASCADE"),
                nullable=False,
                unique=True,
            ),
            sa.Column("provider", sa.String(32), nullable=False, unique=True),
            sa.Column("status", sa.String(32), nullable=False, server_default="not_connected"),
            sa.Column("external_account_id", sa.String(255), nullable=True),
            sa.Column("external_account_name", sa.String(255), nullable=True),
            sa.Column("encrypted_access_token", sa.Text(), nullable=True),
            sa.Column("encrypted_refresh_token", sa.Text(), nullable=True),
            sa.Column("token_type", sa.String(32), nullable=True),
            sa.Column("token_expires_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("scopes", JsonType, nullable=False),
            sa.Column("config_metadata", JsonType, nullable=False),
            sa.Column("sync_cursor", sa.String(512), nullable=True),
            sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("last_error", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index(
            "idx_integration_connections_provider",
            "integration_connections",
            ["provider"],
        )
        op.create_index(
            "idx_integration_connections_status",
            "integration_connections",
            ["status"],
        )

    if not _table_exists("oauth_states"):
        op.create_table(
            "oauth_states",
            sa.Column("state", sa.String(128), primary_key=True),
            sa.Column("provider", sa.String(32), nullable=False),
            sa.Column("code_verifier", sa.String(128), nullable=True),
            sa.Column("redirect_uri", sa.String(512), nullable=True),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index(
            "idx_oauth_states_provider_expires",
            "oauth_states",
            ["provider", "expires_at"],
        )

    if not _table_exists("sync_runs"):
        op.create_table(
            "sync_runs",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column(
                "connection_id",
                sa.String(36),
                sa.ForeignKey("integration_connections.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("provider", sa.String(32), nullable=False),
            sa.Column("trigger", sa.String(32), nullable=False, server_default="manual"),
            sa.Column("status", sa.String(32), nullable=False, server_default="running"),
            sa.Column("items_fetched", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("items_created", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("items_updated", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("items_skipped", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("cursor_before", sa.String(512), nullable=True),
            sa.Column("cursor_after", sa.String(512), nullable=True),
            sa.Column("error_message", sa.Text(), nullable=True),
            sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index(
            "idx_sync_runs_connection_started",
            "sync_runs",
            ["connection_id", "started_at"],
        )
        op.create_index("idx_sync_runs_provider", "sync_runs", ["provider"])

    if not _table_exists("notes"):
        op.create_table(
            "notes",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column(
                "conversation_id",
                sa.String(36),
                sa.ForeignKey("conversations.id", ondelete="CASCADE"),
                nullable=False,
                unique=True,
            ),
            sa.Column("title", sa.String(255), nullable=False),
            sa.Column("body", sa.Text(), nullable=False, server_default=""),
            sa.Column("is_markdown", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("is_pinned", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("is_starred", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("idx_notes_updated_at", "notes", ["updated_at"])

    if not _table_exists("webhook_events"):
        op.create_table(
            "webhook_events",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("provider", sa.String(32), nullable=False),
            sa.Column("external_event_id", sa.String(255), nullable=False),
            sa.Column("payload_hash", sa.String(64), nullable=False),
            sa.Column("status", sa.String(32), nullable=False, server_default="processed"),
            sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint(
                "provider",
                "external_event_id",
                name="uq_webhook_provider_external_id",
            ),
        )
        op.create_index("idx_webhook_events_received", "webhook_events", ["received_at"])


def downgrade() -> None:
    op.drop_table("webhook_events")
    op.drop_table("notes")
    op.drop_table("sync_runs")
    op.drop_table("oauth_states")
    op.drop_table("integration_connections")
    op.drop_index("uq_messages_conversation_external_id", table_name="messages")
    op.drop_index("idx_messages_external_id", table_name="messages")
    op.drop_index("uq_conversations_source_external_thread", table_name="conversations")
