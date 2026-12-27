"""Stage 1 baseline schema (source_accounts, labels, conversations, messages).

Revision ID: 0001_stage1_baseline
Revises:
Create Date: 2026-12-27
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0001_stage1_baseline"
down_revision = None
branch_labels = None
depends_on = None

JsonType = sa.JSON().with_variant(JSONB(), "postgresql")


def _table_exists(name: str) -> bool:
    inspector = sa.inspect(op.get_bind())
    return name in inspector.get_table_names()


def upgrade() -> None:
    if not _table_exists("source_accounts"):
        op.create_table(
            "source_accounts",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("platform", sa.String(32), nullable=False, unique=True),
            sa.Column("display_name", sa.String(100), nullable=False),
            sa.Column("account_handle", sa.String(255), nullable=False),
            sa.Column("status", sa.String(32), nullable=False, server_default="sample"),
            sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_source_accounts_platform", "source_accounts", ["platform"], unique=True)

    if not _table_exists("labels"):
        op.create_table(
            "labels",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("name", sa.String(64), nullable=False, unique=True),
            sa.Column("color", sa.String(24), nullable=False, server_default="#6366f1"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )

    if not _table_exists("conversations"):
        op.create_table(
            "conversations",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column(
                "source_account_id",
                sa.String(36),
                sa.ForeignKey("source_accounts.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("external_thread_id", sa.String(255), nullable=True),
            sa.Column("title", sa.String(255), nullable=False),
            sa.Column("subtitle", sa.String(255), nullable=True),
            sa.Column("snippet", sa.Text(), nullable=False, server_default=""),
            sa.Column("conversation_type", sa.String(32), nullable=False, server_default="chat"),
            sa.Column("participants", JsonType, nullable=False),
            sa.Column("metadata", JsonType, nullable=False),
            sa.Column("unread_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("is_pinned", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("is_starred", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("is_archived", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("last_message_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("idx_conversations_source_account", "conversations", ["source_account_id"])
        op.create_index("idx_conversations_last_message", "conversations", ["last_message_at"])
        op.create_index(
            "idx_conversations_flags",
            "conversations",
            ["is_archived", "is_pinned", "is_starred"],
        )

    if not _table_exists("conversation_labels"):
        op.create_table(
            "conversation_labels",
            sa.Column(
                "conversation_id",
                sa.String(36),
                sa.ForeignKey("conversations.id", ondelete="CASCADE"),
                primary_key=True,
            ),
            sa.Column(
                "label_id",
                sa.String(36),
                sa.ForeignKey("labels.id", ondelete="CASCADE"),
                primary_key=True,
            ),
        )

    if not _table_exists("messages"):
        op.create_table(
            "messages",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column(
                "conversation_id",
                sa.String(36),
                sa.ForeignKey("conversations.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("external_message_id", sa.String(255), nullable=True),
            sa.Column("sender_name", sa.String(150), nullable=False),
            sa.Column("sender_handle", sa.String(255), nullable=False),
            sa.Column("direction", sa.String(16), nullable=False, server_default="inbound"),
            sa.Column("subject", sa.String(255), nullable=True),
            sa.Column("body", sa.Text(), nullable=False),
            sa.Column("metadata", JsonType, nullable=False),
            sa.Column("is_read", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("idx_messages_conversation", "messages", ["conversation_id", "sent_at"])
        op.create_index("idx_messages_sent_at", "messages", ["sent_at"])


def downgrade() -> None:
    op.drop_table("messages")
    op.drop_table("conversation_labels")
    op.drop_table("conversations")
    op.drop_table("labels")
    op.drop_table("source_accounts")
