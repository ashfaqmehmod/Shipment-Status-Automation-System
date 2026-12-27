# Shipment Status Automation System

Production-quality container tracking automation and live operations dashboard for **Soco Metal** (and configurable for any importing company).

## Architecture Overview

```text
Google Sheets  <──(3-way sync, 60s)──>  PostgreSQL 16  <──>  FastAPI API (JWT + RBAC)
                                              ▲                       ▲
Gmail API  ──(poll unread, 60s)──>  Inbound Agent + LLM               │ (30s polling)
                                              │                       ▼
                                    Validation Gate          React + Vite + Tailwind
                                     ├── Safe -> DB + Alerts    Dashboard (Soco Metal)
                                     └── Risky -> Review Queue
                                              ▲
APScheduler Worker (advisory locks) ──> Outbound Agent (grouped, cooldown, DRY_RUN)
                                    ──> Daily Summary Digest (cron UTC)
```

### Tech Stack
- **Backend:** Python 3.12, FastAPI, SQLAlchemy 2.0, Alembic, PostgreSQL 16, `uv`, APScheduler, PyJWT, bcrypt, `tenacity`
- **External Providers (swappable interfaces):** Google Sheets API v4 (`SheetProvider`), Gmail API v1 (`EmailProvider`), Anthropic Messages API (`LLMProvider`)
- **Frontend:** React 18, TypeScript, Vite 6, Tailwind CSS v4, Vitest, Testing Library
- **API Testing:** Bruno collection (`bruno/`)
- **Local Orchestration:** Docker Compose (`db`, `api`, `worker`, `frontend`)

---

## Quick Start

### Option A — Docker Compose (Recommended)
1. Copy the environment template:
   ```powershell
   Copy-Item .env.example .env
   ```
2. Edit `.env` to set a strong `JWT_SECRET_KEY`, `ADMIN_EMAIL`, and `ADMIN_PASSWORD`. Keep `DRY_RUN=true` during initial testing.
3. Start all 4 services:
   ```powershell
   docker compose up --build
   ```
4. Access the system:
   - **Dashboard:** `http://localhost:5173`
   - **API Docs (Swagger):** `http://localhost:8000/docs`
   - **Health Check:** `http://localhost:8000/api/health` and `http://localhost:8000/api/health/detailed`

### Option B — Local Development (Without Docker)
**Backend (`backend/`):**
```powershell
cd backend
uv sync --dev
uv run uvicorn app.main:app --reload --port 8000
```
In a second terminal (runs sheet sync, outbound, inbound, and daily summary jobs):
```powershell
cd backend
uv run python -m app.worker.runner
```

**Frontend (`frontend/`):**
```powershell
cd frontend
npm.cmd install
npm.cmd run dev
```

---

## External Credential Setup

> **Safety rule:** Place all credential files inside `credentials/` (which is git-ignored). Never commit `.env` or any `*credentials*.json` / `*token*.json` file.

### 1. Google Sheets API (Service Account)
1. Open **Google Cloud Console** → create or select a project.
2. Go to **APIs & Services → Library** and enable **Google Sheets API**.
3. Go to **IAM & Admin → Service Accounts** → create a service account (e.g., `shipment-sync-bot`).
4. Under the service account's **Keys** tab, click **Add Key → Create new key → JSON** and save it to:
   ```text
   credentials/google-service-account.json
   ```
5. Create a Google Sheet with a tab named `Containers` (row 1 headers are created automatically on first sync).
6. **Share** the Google Sheet with the service account's `client_email` as **Editor**.
7. Copy the Spreadsheet ID from the URL (`https://docs.google.com/spreadsheets/d/<SPREADSHEET_ID>/edit`).
8. Set in `.env`:
   ```dotenv
   SHEET_PROVIDER=google
   GOOGLE_SHEETS_SPREADSHEET_ID=<SPREADSHEET_ID>
   GOOGLE_SHEETS_WORKSHEET_NAME=Containers
   GOOGLE_SERVICE_ACCOUNT_FILE=credentials/google-service-account.json
   ```

### 2. Gmail API (OAuth 2.0)
1. In the same Google Cloud project, enable **Gmail API**.
2. Configure the **OAuth consent screen** (External/Internal) and add your ops inbox as a test user.
3. Go to **APIs & Services → Credentials → Create Credentials → OAuth client ID** (Application type: **Desktop app**).
4. Download the JSON file and save it to:
   ```text
   credentials/gmail-oauth.json
   ```
5. Generate the refresh token file `credentials/gmail-token.json` once from a machine with a browser:
   ```powershell
   cd backend
   uv run python -c "from google_auth_oauthlib.flow import InstalledAppFlow; from app.providers.gmail import GMAIL_SCOPES; flow = InstalledAppFlow.from_client_secrets_file('../credentials/gmail-oauth.json', GMAIL_SCOPES); creds = flow.run_local_server(port=0); open('../credentials/gmail-token.json', 'w').write(creds.to_json())"
   ```
6. Set in `.env`:
   ```dotenv
   EMAIL_PROVIDER=gmail
   GMAIL_CREDENTIALS_FILE=credentials/gmail-oauth.json
   GMAIL_TOKEN_FILE=credentials/gmail-token.json
   GMAIL_USER_ID=me
   SENDER_EMAIL=logistics@yourdomain.com
   ```

### 3. Anthropic API (Inbound Reply Parsing)
1. Create an API key in the **Anthropic Console**.
2. Set in `.env`:
   ```dotenv
   LLM_PROVIDER=anthropic
   ANTHROPIC_API_KEY=sk-ant-...
   ANTHROPIC_MODEL=claude-3-5-sonnet-latest
   ```

### 4. Going Live (`DRY_RUN=true` → `DRY_RUN=false`)
Before switching off `DRY_RUN`:
- Verify Google Sheet sync round-trips cleanly (`POST /api/containers/sync`).
- Trigger one outbound run (`POST /api/outbound/run`) and inspect emails delivered to `DRY_RUN_RECIPIENT`.
- Trigger one inbound poll (`POST /api/inbound/poll`) and confirm flagged items appear in the **Review Queue**.
- Confirm `DAILY_SUMMARY_RECIPIENT` is set to your ops distribution list.
- Finally set `DRY_RUN=false` in `.env` and restart `api` and `worker`.

---

## Operations Runbook

### How to Pause and Resume the Automation Agent
**Via Dashboard UI (Admin):**
- Go to **Settings → Admin Controls** and click **Pause Automation** (or **Resume Automation**).

**Via API (Admin JWT required):**
```bash
curl -X POST http://localhost:8000/api/system/pause \
  -H "Authorization: Bearer $ADMIN_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"reason": "Investigating carrier notice"}'

curl -X POST http://localhost:8000/api/system/resume \
  -H "Authorization: Bearer $ADMIN_TOKEN"
```

**Emergency SQL Fallback (if API is down):**
```sql
INSERT INTO system_state (key, value, updated_at, updated_by)
VALUES ('agent_paused', '{"paused": true, "reason": "emergency"}'::jsonb, NOW(), 'oncall')
ON CONFLICT (key) DO UPDATE
SET value = EXCLUDED.value, updated_at = NOW(), updated_by = 'oncall';
```

### How to Fix a Wrong Container Update
1. Open the **Dashboard** or **Containers** page and click the eye icon on the container to open its **Audit History**.
2. Identify the erroneous mutation (`old_value` → `new_value`, `actor`, `source_email_id`).
3. Update `status`, `eta`, and `notes` back to the verified values (as **Admin**).
4. Toggle **Locked by Human** ON so future automated emails cannot overwrite the container (any subsequent email will route safely to the **Review Queue**).
5. On the next sync cycle (≤60s) — or by clicking **Sync Sheet Now** — the corrected values push back to Google Sheets automatically.
6. If the wrong change came from a pending email, visit **Review Queue** and click **Reject** (or edit and **Approve & Apply**).

### How to Add a New Shipping Agent
1. Open **Agents** in the left sidebar (Admin role).
2. Fill in **Name**, **Email**, **Company**, and **Shipping Line**, then click **Add Agent**.
   - Alternatively via API: `POST /api/agents`.
3. Assign that agent's email address to the relevant containers (`agent_email` column in Google Sheets or in the Dashboard).
4. To temporarily stop emailing an agent without deleting history, click **Disable** (`is_active=false`).

### Health Checks, Logs & Troubleshooting
- **Liveness:** `GET /api/health` returns `{"status": "ok", "database": "connected"}` (`503` if DB is unreachable).
- **Readiness / Worker Liveness:** `GET /api/health/detailed` reports `worker_status` (`healthy`, `stale`, `paused`, `unknown`), `dry_run`, `pending_review_count`, and `unread_alerts_count`.
- **Structured JSON Logs:** All API and worker logs emit single-line JSON (`LOG_JSON=true`) with `timestamp`, `level`, `request_id` (matching the `X-Request-ID` response header), and automatic redaction of passwords/tokens/API keys.
- **Rate Limits:**
  - External providers use token-bucket throttling (`SHEETS_RATE_LIMIT_PER_SEC`, `GMAIL_RATE_LIMIT_PER_SEC`, `ANTHROPIC_RATE_LIMIT_PER_SEC`) applied on every retry attempt.
  - HTTP API uses a per-IP sliding window (`API_RATE_LIMIT_PER_MINUTE`, returning `429 Too Many Requests` + `Retry-After`). Health endpoints are exempt.

---

## Testing & Quality Gates

**Backend (`backend/`):**
```powershell
uv run ruff check .
uv run black --check .
uv run mypy app tests
uv run pytest -v
```
*(Set `TEST_DATABASE_URL=postgresql+psycopg://...` to run pytest against PostgreSQL; otherwise pytest uses an isolated temporary SQLite database per test.)*

**Frontend (`frontend/`):**
```powershell
npm.cmd run test
npx.cmd tsc --noEmit
npm.cmd run build
```

**Bruno API Collection (`bruno/`):**
Open `bruno/` in Bruno, select the `local` environment, and run requests `01-health` through `09-agents-list`. All `.bru` files are saved as UTF-8 without BOM.
