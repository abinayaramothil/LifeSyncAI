-- LifeSync AI — Stage 1 & Stage 2 PostgreSQL Schema DDL
-- Compatible with PostgreSQL 14+ (SQLAlchemy models also run seamlessly on SQLite for local dev).

CREATE TABLE IF NOT EXISTS source_accounts (
    id              VARCHAR(36) PRIMARY KEY,
    platform        VARCHAR(32) NOT NULL UNIQUE, -- gmail | whatsapp | calendar | telegram | notes
    display_name    VARCHAR(100) NOT NULL,
    account_handle  VARCHAR(255) NOT NULL,
    status          VARCHAR(32) NOT NULL DEFAULT 'sample', -- sample | connected | not_connected | syncing | auth_required | sync_failed
    last_synced_at  TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS labels (
    id              VARCHAR(36) PRIMARY KEY,
    name            VARCHAR(64) NOT NULL UNIQUE,
    color           VARCHAR(24) NOT NULL DEFAULT '#6366f1',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS conversations (
    id                  VARCHAR(36) PRIMARY KEY,
    source_account_id   VARCHAR(36) NOT NULL REFERENCES source_accounts(id) ON DELETE CASCADE,
    external_thread_id  VARCHAR(255),
    title               VARCHAR(255) NOT NULL,
    subtitle            VARCHAR(255),
    snippet             TEXT NOT NULL DEFAULT '',
    conversation_type   VARCHAR(32) NOT NULL DEFAULT 'chat', -- email | chat | event | note
    participants        JSONB NOT NULL DEFAULT '[]'::jsonb,
    metadata            JSONB NOT NULL DEFAULT '{}'::jsonb,
    unread_count        INTEGER NOT NULL DEFAULT 0,
    is_pinned           BOOLEAN NOT NULL DEFAULT FALSE,
    is_starred          BOOLEAN NOT NULL DEFAULT FALSE,
    is_archived         BOOLEAN NOT NULL DEFAULT FALSE,
    last_message_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_conversations_source_external_thread UNIQUE (source_account_id, external_thread_id)
);

CREATE INDEX IF NOT EXISTS idx_conversations_source_account ON conversations(source_account_id);
CREATE INDEX IF NOT EXISTS idx_conversations_last_message ON conversations(last_message_at DESC);
CREATE INDEX IF NOT EXISTS idx_conversations_flags ON conversations(is_archived, is_pinned, is_starred);

CREATE TABLE IF NOT EXISTS conversation_labels (
    conversation_id VARCHAR(36) NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    label_id        VARCHAR(36) NOT NULL REFERENCES labels(id) ON DELETE CASCADE,
    PRIMARY KEY (conversation_id, label_id)
);

CREATE TABLE IF NOT EXISTS messages (
    id                  VARCHAR(36) PRIMARY KEY,
    conversation_id     VARCHAR(36) NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    external_message_id VARCHAR(255),
    sender_name         VARCHAR(150) NOT NULL,
    sender_handle       VARCHAR(255) NOT NULL,
    direction           VARCHAR(16) NOT NULL DEFAULT 'inbound', -- inbound | outbound | system
    subject             VARCHAR(255),
    body                TEXT NOT NULL,
    metadata            JSONB NOT NULL DEFAULT '{}'::jsonb,
    is_read             BOOLEAN NOT NULL DEFAULT TRUE,
    sent_at             TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_messages_conversation_external_id UNIQUE (conversation_id, external_message_id)
);

CREATE INDEX IF NOT EXISTS idx_messages_conversation ON messages(conversation_id, sent_at ASC);
CREATE INDEX IF NOT EXISTS idx_messages_sent_at ON messages(sent_at DESC);
CREATE INDEX IF NOT EXISTS idx_messages_external_id ON messages(external_message_id);

-- ============================================================================
-- Stage 2 Tables — Real Data Source Integrations
-- ============================================================================

CREATE TABLE IF NOT EXISTS integration_connections (
    id                      VARCHAR(36) PRIMARY KEY,
    source_account_id       VARCHAR(36) NOT NULL UNIQUE REFERENCES source_accounts(id) ON DELETE CASCADE,
    provider                VARCHAR(32) NOT NULL UNIQUE, -- gmail | calendar | notes | whatsapp
    status                  VARCHAR(32) NOT NULL DEFAULT 'not_connected',
    external_account_id     VARCHAR(255),
    external_account_name   VARCHAR(255),
    encrypted_access_token  TEXT,
    encrypted_refresh_token TEXT,
    token_type              VARCHAR(32),
    token_expires_at        TIMESTAMPTZ,
    scopes                  JSONB NOT NULL DEFAULT '[]'::jsonb,
    config_metadata         JSONB NOT NULL DEFAULT '{}'::jsonb,
    sync_cursor             VARCHAR(512),
    last_synced_at          TIMESTAMPTZ,
    last_error              TEXT,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_integration_connections_provider ON integration_connections(provider);
CREATE INDEX IF NOT EXISTS idx_integration_connections_status ON integration_connections(status);

CREATE TABLE IF NOT EXISTS oauth_states (
    state           VARCHAR(128) PRIMARY KEY,
    provider        VARCHAR(32) NOT NULL,
    code_verifier   VARCHAR(128),
    redirect_uri    VARCHAR(512),
    expires_at      TIMESTAMPTZ NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_oauth_states_provider_expires ON oauth_states(provider, expires_at);

CREATE TABLE IF NOT EXISTS sync_runs (
    id              VARCHAR(36) PRIMARY KEY,
    connection_id   VARCHAR(36) NOT NULL REFERENCES integration_connections(id) ON DELETE CASCADE,
    provider        VARCHAR(32) NOT NULL,
    trigger         VARCHAR(32) NOT NULL DEFAULT 'manual',
    status          VARCHAR(32) NOT NULL DEFAULT 'running',
    items_fetched   INTEGER NOT NULL DEFAULT 0,
    items_created   INTEGER NOT NULL DEFAULT 0,
    items_updated   INTEGER NOT NULL DEFAULT 0,
    items_skipped   INTEGER NOT NULL DEFAULT 0,
    cursor_before   VARCHAR(512),
    cursor_after    VARCHAR(512),
    error_message   TEXT,
    started_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at    TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_sync_runs_connection_started ON sync_runs(connection_id, started_at DESC);
CREATE INDEX IF NOT EXISTS idx_sync_runs_provider ON sync_runs(provider);

CREATE TABLE IF NOT EXISTS notes (
    id              VARCHAR(36) PRIMARY KEY,
    conversation_id VARCHAR(36) NOT NULL UNIQUE REFERENCES conversations(id) ON DELETE CASCADE,
    title           VARCHAR(255) NOT NULL,
    body            TEXT NOT NULL DEFAULT '',
    is_markdown     BOOLEAN NOT NULL DEFAULT TRUE,
    is_pinned       BOOLEAN NOT NULL DEFAULT FALSE,
    is_starred      BOOLEAN NOT NULL DEFAULT FALSE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_notes_updated_at ON notes(updated_at DESC);

CREATE TABLE IF NOT EXISTS webhook_events (
    id                  VARCHAR(36) PRIMARY KEY,
    provider            VARCHAR(32) NOT NULL,
    external_event_id   VARCHAR(255) NOT NULL,
    payload_hash        VARCHAR(64) NOT NULL,
    status              VARCHAR(32) NOT NULL DEFAULT 'processed',
    received_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_webhook_provider_external_id UNIQUE (provider, external_event_id)
);

CREATE INDEX IF NOT EXISTS idx_webhook_events_received ON webhook_events(received_at DESC);
