# LifeSync AI — Evidence-Aware Intelligent Personal Life Management System

An Evidence-Aware Intelligent Personal Life Management System, built **incrementally**.

> **Current Status:** **Stage 1 (Unified Inbox)** ✅ and **Stage 2 (Real Data Source Integrations)** ✅ are completed and tested.  
> Stage 3 (AI Text Extraction & Normalization) and later stages are intentionally pending until the live data foundation is in place.

---

## Project Overview & Objectives

LifeSync AI consolidates fragmented personal communications, schedules, and notes into a single, searchable, provenance-preserving unified inbox—creating a clean data foundation for downstream evidence-aware commitment tracking, conflict detection, and intelligent scheduling.

**Core Objectives:**
- Provide a unified, Beeper-inspired messaging and information workspace across email, messaging, calendar events, and personal notes.
- Connect real external data sources securely via OAuth 2.0, database-backed persistence, and verified webhooks while preserving original source identifiers, metadata, and timestamps.
- Maintain strict security and privacy boundaries (Fernet-encrypted OAuth tokens at rest, OAuth CSRF state + PKCE validation, HMAC-SHA256 webhook verification, and zero scraping of personal end-to-end encrypted WhatsApp chats).
- Keep the data schema forward-compatible for Stage 3+ AI extraction, evidence versioning, and conflict reconciliation.

---

## Stage 1 — Unified Inbox (COMPLETED)

- **Three-column unified inbox** (inspired by Beeper, with original **LifeSync AI** branding):
  1. **Source Sidebar** — All Inbox, Unread, Starred, Pinned, Archived, platform filters (**Gmail**, **WhatsApp**, **Calendar**, **Telegram**, **Notes**), custom **Labels**, live unread counts, and Light/Dark theme toggle.
  2. **Conversation List** — Real-time cross-platform search, filter tabs, source badges, unread indicators, pinned/starred badges, snippet preview, and timestamps.
  3. **Conversation Preview** — Full message thread adapted by platform (email headers, chat bubbles, calendar event metadata card, structured notes), inline composer to store new messages/notes, and a **Source Details Drawer** displaying raw provenance metadata ready for Stages 3–4.
- **Persistent Storage** — FastAPI + SQLAlchemy 2.x backend backed by SQLite out of the box (zero setup) and **100% PostgreSQL-compatible** (`DATABASE_URL` + `docs/schema.sql` + `docker-compose.yml`).
- **Full CRUD & Organization** — Create new notes or sample messages, reply inside threads, mark read/unread, pin/unpin, star/unstar, archive/unarchive, add/remove labels, and search across senders, subjects, message bodies, and labels.
- **Keyboard Shortcuts** — `/` or `Ctrl+K` (focus search), `J`/`K` (next/previous conversation), `U` (toggle unread), `P` (pin), `S` (star), `E` (archive), `I` (toggle details drawer), `N` (new note/message).
- **Automated Tests** — Backend `pytest` suite covering health, sources, seeding idempotency, filtering, search, labels, conversation updates, and message creation.

---

## Stage 2 — Real Data Source Integrations (COMPLETED)

All Stage 2 integrations reuse and extend the existing `SourceAccount`, `Conversation`, `Message`, and `Label` models with non-destructive Alembic migrations (`integration_connections`, `oauth_states`, `sync_runs`, `notes`, `webhook_events`) and appear directly inside the unified inbox.

### 1. Gmail Integration
- **Google OAuth 2.0 + PKCE (S256)** with persisted CSRF state validation and minimum-necessary read-only scope (`https://www.googleapis.com/auth/gmail.readonly`).
- **Encrypted Token Storage & Auto-Refresh** — Access and refresh tokens are encrypted at rest using Fernet (`cryptography`) and automatically refreshed before expiry; revoked/expired permissions transition cleanly to `auth_required`.
- **Paginated & Incremental Synchronization** — Paginates initial email sync (`nextPageToken`), synchronizes new emails incrementally using `historyId` (with automatic fallback when `404` indicates an expired cursor), and prevents duplicate insertion via external thread/message ID checks and uniqueness constraints.
- **MIME Email Parsing & Inbox Mapping** — Parses sender, recipients, CC, subject, `text/plain` and `text/html` fallback bodies, attachment metadata, RFC Message-ID, labels, and original timestamps; maps threads to `Conversation` (`conversation_type="email"`) and messages to `Message`.
- **Resilience** — Bounded retries with exponential backoff / `Retry-After` handling for `429` rate limits and transient `5xx`/timeout failures.

### 2. Google Calendar Integration
- **Google OAuth 2.0 + PKCE (S256)** with minimum-necessary read-only scope (`https://www.googleapis.com/auth/calendar.readonly`), encrypted token lifecycle, and disconnect/revoke support.
- **Paginated & Incremental Sync (`syncToken`)** — Supports multi-page event sync and incremental updates using Google Calendar's `syncToken` (with automatic full resync fallback on `410 Gone`).
- **Updates & Cancellations** — Updates modified events in place without duplicates and detects cancelled/deleted events (`status="cancelled"`), marking them clearly in both structured metadata and the UI event card.
- **Unified Event Storage** — Stores events using `Conversation(conversation_type="event")` and `Message` with structured JSON metadata (`start_time`, `end_time`, `location`, `organizer`, `attendees`, `event_status`, `html_link`, and `event_card`).

### 3. Persistent Personal Notes
- **Full Database-Backed CRUD & Search** — Create (`POST /api/v1/notes`), list/search (`GET /api/v1/notes?q=...`), inspect (`GET /api/v1/notes/{id}` & `/by-conversation/{conversation_id}`), edit (`PATCH /api/v1/notes/{id}`), and delete (`DELETE /api/v1/notes/{id}`) notes persisted in SQLite or PostgreSQL across restarts.
- **Unified Inbox Synchronization & Markdown Support** — Each note is stored in the `notes` table linked 1:1 to a unified inbox `Conversation` (`conversation_type="note"`) and rendered with Markdown-friendly headings, bullets, checklists (`[x]` / `[ ]`), bold text, and inline code, plus an inline editor in the preview pane.

### 4. WhatsApp Business Cloud API Integration
- **Privacy-First Boundary** — Never scrapes or monitors private end-to-end encrypted WhatsApp accounts. Processes only messages intentionally sent or forwarded by the user to the configured LifeSync WhatsApp Business number.
- **Webhook Verification & Signature Validation** — Implements Meta's `GET /api/v1/integrations/whatsapp/webhook` subscription verification handshake (`hub.mode`, `hub.verify_token`, `hub.challenge`) and `POST /api/v1/integrations/whatsapp/webhook` with constant-time `X-Hub-Signature-256` HMAC-SHA256 verification when `WHATSAPP_APP_SECRET` is set.
- **Parsing, Deduplication & Truthful Status** — Parses incoming text messages (including forwarded context, sender name/number, `wamid`, and original timestamp), detects duplicate webhook deliveries via `webhook_events` and `external_message_id`, stores messages in the WhatsApp section of the unified inbox, and truthfully reports `not_connected` with missing configuration hints whenever credentials are absent.

### 5. Frontend Integration Management
- **Integrations Manager Modal & Contextual Source Status Bars** — Displays real 5-state status badges (**Connected**, **Not connected**, **Synchronizing**, **Authentication required**, **Sync failed**), last synchronized timestamps, Connect / Reconnect / Disconnect / Manual Sync actions, loading spinners, actionable error/re-auth messages, WhatsApp webhook configuration status, and recent sync run history—all without redesigning the Stage 1 three-column interface.

---

## Technology Stack

| Layer | Technologies |
| --- | --- |
| **Frontend** | React 18, TypeScript, Vite 6, Tailwind CSS v4, Lucide Icons |
| **Backend** | FastAPI, Python 3.13+, Pydantic v2, SQLAlchemy 2.x, Alembic, `httpx`, `cryptography` (Fernet) |
| **Database** | SQLite (zero-setup local development) & PostgreSQL 16 (production-ready via `DATABASE_URL` & JSONB support) |
| **Infrastructure** | Docker Compose (optional PostgreSQL 16 + Redis 7 provisioned for PostgreSQL deployment and upcoming stages) |
| **Testing** | `pytest`, FastAPI `TestClient`, `httpx.MockTransport`, TypeScript (`tsc`), Vite production build |

---

## Project Architecture & Structure

```text
Lifesync_ai-main/
├── README.md
├── docker-compose.yml                  # Optional PostgreSQL 16 + Redis 7 services
├── docs/
│   ├── STAGE1_ARCHITECTURE.md          # Stage 1 design specification & ER diagram
│   └── schema.sql                      # PostgreSQL DDL (Stage 1 + Stage 2 tables & constraints)
├── backend/
│   ├── .env.example                    # Environment variable template (no real secrets)
│   ├── requirements.txt                # Python dependencies
│   ├── alembic.ini                     # Alembic migration configuration
│   ├── alembic/
│   │   ├── env.py
│   │   └── versions/
│   │       ├── 0001_stage1_baseline.py
│   │       └── 0002_stage2_integrations.py
│   ├── app/
│   │   ├── main.py                     # FastAPI app, CORS, lifespan setup, router registration
│   │   ├── config.py                   # Environment-based settings
│   │   ├── database.py                 # SQLAlchemy engine & session management
│   │   ├── models.py                   # ORM models (Stage 1 + Stage 2)
│   │   ├── schemas.py                  # Pydantic v2 request/response DTOs
│   │   ├── serializers.py              # Model-to-DTO serializers
│   │   ├── security.py                 # Fernet token encryption, PKCE/state, HMAC-SHA256
│   │   ├── seed.py                     # Idempotent Stage 1 sample dataset seeder
│   │   ├── integrations/
│   │   │   ├── base.py                 # BaseIntegration, status enum, retry HTTP client, sync tracking
│   │   │   ├── gmail/                  # auth.py, client.py, mapper.py, service.py
│   │   │   ├── google_calendar/        # auth.py, client.py, mapper.py, service.py
│   │   │   ├── notes/                  # service.py (persistent Notes CRUD & inbox sync)
│   │   │   └── whatsapp/               # client.py, webhook.py, mapper.py, service.py
│   │   └── routers/
│   │       ├── health.py
│   │       ├── sources.py
│   │       ├── labels.py
│   │       ├── conversations.py
│   │       ├── search.py
│   │       ├── integrations.py         # Unified status overview & sync history
│   │       ├── gmail.py                # Gmail OAuth, sync, status, disconnect
│   │       ├── calendar.py             # Calendar OAuth, sync, status, disconnect
│   │       ├── notes.py                # Personal Notes CRUD & search
│   │       └── whatsapp.py             # WhatsApp status & Cloud API webhook endpoints
│   └── tests/
│       ├── conftest.py
│       ├── test_stage1_api.py
│       ├── test_gmail_integration.py
│       ├── test_calendar_integration.py
│       ├── test_notes_integration.py
│       ├── test_whatsapp_integration.py
│       └── test_integrations_status_and_migrations.py
└── frontend/
    ├── package.json
    ├── vite.config.ts
    └── src/
        ├── App.tsx                     # Three-column inbox, OAuth callback handling, state management
        ├── api/client.ts               # Typed REST client for Stage 1 & Stage 2 APIs
        ├── types/inbox.ts              # Shared TypeScript interfaces
        ├── utils/format.ts             # Platform styles, timestamps, avatars
        └── components/
            ├── SourceSidebar.tsx       # Views, live source status indicators, Integrations button, labels
            ├── ConversationList.tsx    # Search, filters, contextual integration status/sync bar
            ├── ConversationItem.tsx    # Thread list row
            ├── ConversationPreview.tsx # Thread viewer, inline Markdown Note editor, composer
            ├── MessageBubble.tsx       # Adaptive Email, Chat, Calendar Event, and Markdown Note cards
            ├── DetailsDrawer.tsx       # Provenance metadata, labels, participants
            ├── ComposeModal.tsx        # Persistent Note creation & local message composer
            ├── IntegrationsModal.tsx   # Connect/Disconnect/Sync, WhatsApp status, sync run history
            ├── SourceBadge.tsx
            └── EmptyState.tsx
```

---

## Installation & Local Development

### 1. Backend (FastAPI)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

- API base URL: `http://localhost:8000/api/v1`
- Interactive OpenAPI docs: `http://localhost:8000/docs`
- SQLite database file (`backend/lifesync.db`) is automatically created and seeded on first startup when `AUTO_SEED=true` (set `AUTO_SEED=false` if you want an empty inbox for live synced data only).

### 2. Frontend (React + TypeScript + Tailwind CSS)

```powershell
cd frontend
npm install
npm run dev
```

- App URL: `http://localhost:5173`
- Proxies `/api` requests automatically to `http://127.0.0.1:8000`.

### 3. Optional: PostgreSQL + Redis via Docker

```powershell
docker compose up -d
```

Then copy `backend/.env.example` to `backend/.env`, uncomment the PostgreSQL `DATABASE_URL`, and run `alembic upgrade head` inside `backend/`.

---

## Environment Variables Setup

Create `backend/.env` from [`backend/.env.example`](backend/.env.example). **Never commit `.env` files or credentials to version control.**

| Variable | Purpose | Required For |
| --- | --- | --- |
| `APP_ENV` | `development` or `production` | All environments |
| `DATABASE_URL` | SQLite (default) or PostgreSQL connection string | Database persistence |
| `CORS_ORIGINS` | Allowed frontend origins (comma-separated) | Local/deployed frontend |
| `FRONTEND_URL` | Frontend redirect target after OAuth callback | Gmail & Calendar OAuth |
| `BACKEND_PUBLIC_URL` | Public backend base URL for default OAuth callbacks | Gmail & Calendar OAuth |
| `AUTO_SEED` | `true` to seed Stage 1 sample conversations on empty DB | Optional |
| `TOKEN_ENCRYPTION_KEY` | Fernet key to encrypt OAuth tokens at rest (generate via `Fernet.generate_key()`) | Production (auto-generated dev key locally if unset) |
| `GOOGLE_CLIENT_ID` | Google Cloud OAuth 2.0 Web Client ID | Gmail & Google Calendar |
| `GOOGLE_CLIENT_SECRET` | Google Cloud OAuth 2.0 Web Client Secret | Gmail & Google Calendar |
| `GOOGLE_GMAIL_REDIRECT_URI` | Defaults to `http://localhost:8000/api/v1/integrations/gmail/callback` | Gmail OAuth |
| `GOOGLE_CALENDAR_REDIRECT_URI` | Defaults to `http://localhost:8000/api/v1/integrations/calendar/callback` | Google Calendar OAuth |
| `WHATSAPP_VERIFY_TOKEN` | Secret token for Meta webhook `GET` verification handshake | WhatsApp Business Cloud API |
| `WHATSAPP_ACCESS_TOKEN` | Meta Graph API access token for your WhatsApp Business app | WhatsApp Business Cloud API |
| `WHATSAPP_PHONE_NUMBER_ID` | Configured LifeSync WhatsApp Business phone number ID | WhatsApp Business Cloud API |
| `WHATSAPP_APP_SECRET` | Meta App Secret used to verify `X-Hub-Signature-256` on incoming webhooks | WhatsApp Business Cloud API |
| `WHATSAPP_API_VERSION` | Meta Graph API version (defaults to `v21.0`) | WhatsApp Business Cloud API |

> **Google Cloud Console setup:** Enable both the **Gmail API** and **Google Calendar API**, create a Web Application OAuth 2.0 Client, and register both redirect URIs listed above.  
> **Personal Notes** require no external credentials and work immediately out of the box.

---

## Testing Instructions

All automated tests use isolated SQLite databases and mocked external HTTP transports (`httpx.MockTransport`)—**no real Google or WhatsApp credentials are required** to run the test suite.

### Backend Tests (22 tests)

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```

Covers:
- Stage 1 unified inbox APIs (health, idempotent seeding, sources, stats, filtering, search, labels, conversation/message CRUD).
- Gmail OAuth 2.0 flow, PKCE/CSRF state validation, encrypted token storage, token refresh/revocation, MIME/HTML parsing, pagination, incremental `historyId` sync, duplicate detection, and `404`/`429` handling.
- Google Calendar event mapping, OAuth, pagination, incremental `syncToken` updates, cancelled event handling, and `410 Gone` resync fallback.
- Personal Notes CRUD, search, unified inbox synchronization, and persistence across database restarts.
- WhatsApp Business Cloud API configuration status, webhook verification handshake, `X-Hub-Signature-256` signature verification, text/forwarded message parsing, and duplicate webhook detection.
- Unified integration status APIs and Alembic `upgrade head` migration verification.

### Frontend Type Check & Production Build

```powershell
cd frontend
npm run typecheck
npm run build
```

---

## Documentation

- [Stage 1 Architecture, Schema & API Spec](docs/STAGE1_ARCHITECTURE.md)
- [PostgreSQL Schema DDL (Stage 1 + Stage 2)](docs/schema.sql)

---

## Roadmap

- **Stage 1: Unified Inbox** — **COMPLETED**
- **Stage 2: Real Data Integrations** — **COMPLETED**
- **Stage 3: AI Text Extraction & Normalization** — **PENDING**
- **Stage 4: Evidence-Aware Commitments & Version Tracking** — **PENDING**
- **Stage 5: Conflict Detection & Reconciliation** — **PENDING**
- **Stage 6: Dynamic Dependency Graph** — **PENDING**
- **Stage 7: Cascading Impact Analysis** — **PENDING**
- **Stage 8: Constraint-Aware Scheduling** — **PENDING**
- **Stage 9: Newborn Vaccination Reminder Module** — **PENDING**
- **Stage 10: WhatsApp Intelligence & End-to-End Integration** — **PENDING**
