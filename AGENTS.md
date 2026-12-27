# AGENTS.md — Shipment Status Automation System

## Project Identity
- **Name:** Shipment Status Automation System
- **Purpose:** Automate container tracking by syncing Google Sheets with PostgreSQL, emailing shipping agents on schedule, parsing replies with an LLM, validating updates through a human review queue, generating alerts, and presenting a live dashboard.
- **Stack:**
  - Backend: Python 3.12, FastAPI, SQLAlchemy 2.0, Alembic, PostgreSQL 16, `uv`
  - Providers: Google Sheets API (`SheetProvider`), Gmail API (`EmailProvider`), Anthropic API (`LLMProvider`)
  - Frontend (Phase 5): React, TypeScript, Vite, Tailwind CSS, Vitest
  - Local Orchestration: Docker Compose (`db`, `api`, `worker`, `frontend`)

## Paths & Commands
- **Backend root:** `backend/`
- **Frontend root:** `frontend/`
- **Install backend deps:** `cd backend; uv sync --dev`
- **Run migrations:** `cd backend; uv run alembic upgrade head`
- **Lint & format check:** `cd backend; uv run ruff check .; uv run black --check .`
- **Type check:** `cd backend; uv run mypy app tests`
- **Tests:** `cd backend; uv run pytest -v` (uses `TEST_DATABASE_URL` when set, otherwise isolated SQLite fallback)
- **API dev server:** `cd backend; uv run uvicorn app.main:app --reload --port 8000`
- **Worker process:** `cd backend; uv run python -m app.worker.runner`

## Core Entities
- `shipping_agents` — Directory of shipping agents and cooldown tracking (`last_emailed_at`)
- `containers` — Container shipment state, sync snapshot, lock flag, and derived `days_to_port`
- `email_messages` — Outbound/inbound email log, thread linking, and raw LLM output
- `review_queue` — Flagged updates awaiting human approval/edit/rejection
- `alerts` — Approaching port, arrived at port, delayed, and in-transit notifications
- `audit_log` — Immutable append-only history of every field change
- `users` — Dashboard users with RBAC roles (`admin`, `finance`, `viewer`)
- `system_state` — Operational flags (`agent_paused`, heartbeats, sync timestamps)

## Key Safety & Architecture Rules
- Never hardcode secrets, credentials, or real PII. Default `DRY_RUN=true`.
- Core entities use soft deletes (`deleted_at IS NULL`); `audit_log` is immutable.
- Every external call (Sheets, Gmail, LLM) uses explicit timeouts, retry/backoff, and error logging.
- Conflict rule for two-way sync: **Sheet wins** when both DB and Sheet change within the same window, and the overwrite is recorded in `audit_log`.
- Follow `.agent/rules/code-style-mentorship.md` (<35-line functions, `# WHY` comments, 3-bullet "How to Explain This" summary) and `.agent/rules/fullstack-architecture.md`.

## Active Phase
- **Phase 6 — Hardening (Production Ready)** (structured JSON logging, token-bucket & HTTP rate limiting, `/api/health/detailed` worker check, daily summary email cron job, README & operations runbook).
