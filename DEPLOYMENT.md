# Deployment Guide — Shipment Status Automation System

Complete free-tier production deployment documentation for the **Soco Metal Shipment Status Automation System**.

## 1. Live URLs & Identifiers

| Resource | Value |
| :--- | :--- |
| **Live Website (Vercel)** | https://shipmentautomationsystem.vercel.app |
| **Live Backend API Base** | https://shipmentautomationsystem.vercel.app/api |
| **Health Check** | https://shipmentautomationsystem.vercel.app/api/health |
| **Detailed Health Check** | https://shipmentautomationsystem.vercel.app/api/health/detailed |
| **Interactive API Docs (Swagger)** | https://shipmentautomationsystem.vercel.app/docs |
| **OpenAPI Schema** | https://shipmentautomationsystem.vercel.app/openapi.json |
| **GitHub Repository** | https://github.com/ashfaqmehmod/Shipment-Status-Automation-System |
| **Production Branch** | `main` |
| **Latest Vercel Deployment ID** | `dpl_DuzL3FR8Rs8JWzSPY41bX1rcWHD8` (commit `d36d830`) |
| **Neon Project** | `shipment` (`young-brook-43515725`, org `org-dry-cake-49033775`, branch `production` / `br-small-bird-brnf0b2t`) |
| **Neon Console** | https://console.neon.tech/app/projects/young-brook-43515725/ |

## 2. Deployment Architecture

The production stack runs on **free tiers only** (`$0/month`) using a single-origin Vercel + Neon topology so the frontend and API share the same origin with zero cross-origin friction:

```text
Browser (Desktop / Mobile)
        │
        ▼
Vercel Hobby (https://shipmentautomationsystem.vercel.app)
  ├─ api/index.py  (Python 3.12 FastAPI ASGI serverless function)
  │    ├─ GET  /            → serves Vite SPA (public/index.html, Cache-Control: no-cache)
  │    ├─ GET  /assets/*    → mounts Vite hashed JS/CSS bundles from public/assets
  │    ├─ GET  /docs        → FastAPI Swagger UI
  │    ├─ ALL  /api/*       → FastAPI routers (auth, dashboard, containers, review-queue, alerts, agents, system, cron)
  │    └─ SQLAlchemy 2.0 + NullPool (psycopg v3)
        │
        ▼
Neon PostgreSQL (Free Tier, project: young-brook-43515725)
  └─ 9 tables: alembic_version, shipping_agents, containers, email_messages,
     review_queue, alerts, audit_log, users, system_state
```

### Why No `rewrites` in `vercel.json`?
Vercel CLI detects `api/index.py` as a FastAPI backend framework project and replaces the request path with a rewrite destination if `rewrites` are declared. Keeping `vercel.json` free of `rewrites`, copying `frontend/dist` into `public/` during `buildCommand`, bundling `public/**` via `functions["api/index.py"].includeFiles`, and serving `index.html` + `/assets` from `api/index.py` ensures every route (`/`, `/assets/*`, `/api/*`, `/docs`) reaches FastAPI with its original path intact.

### Optional 24/7 Worker Alternative (`render.yaml`)
A ready-to-use Render Blueprint is included at `render.yaml` (`rootDir: backend`, `requirements.txt`, `alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT`). If you later want continuous 60-second APScheduler background polling (`sheet_sync`, `inbound`, `outbound`, `daily_summary`) on a persistent process, deploy the backend to Render Free and point `VITE_API_BASE_URL` on Vercel to the Render URL.

## 3. Database Setup & Verification (Neon PostgreSQL)

- **Driver Normalization:** `backend/app/config.py` automatically converts Neon's `postgres://` / `postgresql://` connection strings to `postgresql+psycopg://` for SQLAlchemy 2.0 + `psycopg` v3.
- **Connection Pooling:** `backend/app/database.py` automatically selects `NullPool` when `VERCEL` is set, avoiding stale pooled connections in serverless invocations.
- **Schema Migration:** Applied `alembic upgrade head` (`0001_initial_schema`).
- **Live Table Counts (after idempotent demo seed):**
  - `alembic_version`: `1`
  - `shipping_agents`: `3`
  - `containers`: `10`
  - `review_queue`: `2`
  - `alerts`: `4`
  - `users`: `3` (`admin@example.com`, `finance@example.com`, `viewer@example.com`)
  - `system_state`: `1`
  - `email_messages`: `0`
  - `audit_log`: `0` (populated on mutations; verified live via CRUD smoke test)

## 4. Environment Variables (Names Only — Never Commit Values)

Set production values exclusively in the **Vercel Dashboard → Project Settings → Environment Variables** (or via `vercel env add`). Local secrets belong in `.env` / `.env.local`, both ignored by `.gitignore`.

### Configured on Vercel Production
- `DATABASE_URL` — Pooled Neon PostgreSQL connection string
- `JWT_SECRET_KEY` — Secret key for HS256 JWT tokens (48-byte random string)
- `CRON_SECRET` — Shared secret required by Vercel cron endpoints
- `APP_ENV` — `production`
- `DRY_RUN` — `true` (safety lock; prevents emailing real shipping agents)
- `PORT_NAME` — `Matadi Port`
- `SEED_DEMO_DATA` — `false` (already seeded idempotently)
- `CORS_ORIGINS` — `https://shipmentautomationsystem.vercel.app` (parsed safely with Pydantic `NoDecode`)

### Optional Provider & Hardening Variables (see `.env.example`)
- `SHEET_PROVIDER`, `GOOGLE_SHEETS_SPREADSHEET_ID`, `GOOGLE_SHEETS_WORKSHEET_NAME`, `GOOGLE_SERVICE_ACCOUNT_JSON`
- `EMAIL_PROVIDER`, `GMAIL_TOKEN_JSON`, `GMAIL_USER_ID`, `SENDER_EMAIL`, `DRY_RUN_RECIPIENT`
- `LLM_PROVIDER`, `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL`
- `ADMIN_EMAIL`, `ADMIN_PASSWORD`
- `DAILY_SUMMARY_RECIPIENT`, `DAILY_SUMMARY_HOUR_UTC`, `DAILY_SUMMARY_MINUTE_UTC`
- `API_RATE_LIMIT_PER_MINUTE`, `SHEETS_RATE_LIMIT_PER_SEC`, `GMAIL_RATE_LIMIT_PER_SEC`, `ANTHROPIC_RATE_LIMIT_PER_SEC`
- `VITE_API_BASE_URL` (only needed if hosting frontend and backend on separate origins)

## 5. Production Verification Report

### API & Database Smoke Test (`live_smoke_test.py` against Neon)
- `GET /` → `200` (`<div id="root">` present, `Cache-Control: no-cache, must-revalidate`)
- `GET /assets/index-CdlOK-LE.js` → `200` (`221,132` bytes)
- `GET /assets/index-BvzPMSSm.css` → `200` (`30,976` bytes)
- `GET /api/health` → `200` (`{"status":"ok","database":"connected"}`)
- `GET /api/health/detailed` → `200` (`database: "connected"`, `worker_status: "stale"` — expected in serverless mode, `dry_run: true`)
- `GET /docs` & `GET /openapi.json` → `200`
- `POST /api/auth/login` → `200`
- `GET /api/dashboard/overview` → `200` (`total=10`, `in_transit=4`, `at_port=1`, `unread_alerts=4`, `pending_reviews=2`)
- Full Neon CRUD cycle: `POST /api/containers` (`201`) → `GET /api/containers?search=TEST9999991` (`200`) → `PATCH /api/containers/12` (`200`) → `GET /api/containers/12/audit` (`200`, `4` entries) → `DELETE /api/containers/12` soft-delete (`204`)
- `GET /api/containers/export?format=csv` → `200` (`2,333` bytes)
- `GET /api/alerts`, `GET /api/review-queue`, `GET /api/agents`, `GET /api/system/status` → `200`

### Live Browser Verification (Desktop `1280×800` & Mobile `390×844`)
- **Login & Navigation:** Signed in cleanly; all sections (`Dashboard`, `Containers`, `Review Queue`, `Alerts`, `Agents`, `Reports` export modal, `Settings`) rendered live Neon data with zero console errors and zero HTTP `>= 400` responses.
- **Desktop (`1280×800`):** All 5 KPI card labels render without ellipsis truncation; Dashboard `Containers` table spans full width inside `<main>` with all 8 columns (`Container No.`, `Shipping Line`, `Vessel Name`, `Origin`, `ETA / ETD`, `Current Status`, `Days to Matadi`, `Actions`) visible without horizontal clipping.
- **Mobile (`390×844`):** Zero horizontal overflow (`scrollWidth <= 390px`); sidebar is hidden off-canvas by default; hamburger menu button opens the `240px` drawer and closes cleanly via the close button or nav item selection.

### Local Test Suites
- Backend: `ruff check .` (pass), `black --check .` (pass), `mypy app tests` (pass), `pytest -v` (43 passed), `pytest tests/test_vercel_serverless.py -v` (4 passed).
- Frontend: `vitest run` (3 passed), `tsc --noEmit && vite build` (pass).

## 6. Known Free-Tier Limitations & Post-Deploy Security Actions

1. **No 24/7 APScheduler Worker on Vercel:** Serverless functions run per request. Vercel Hobby limits native cron jobs to once/day, so `/api/health/detailed` reports `worker_status: "stale"` until you attach a persistent worker (e.g., Render Free via `render.yaml`) or call the cron endpoints externally with `CRON_SECRET`.
2. **Neon Scale-to-Zero Cold Starts:** First request after idle may take 1–3 seconds while the Neon compute wakes up.
3. **`DRY_RUN=true` Safety Default:** Outbound email sending, live Google Sheets sync, and live Anthropic extraction remain mocked until real provider secrets are added to Vercel and `DRY_RUN` is explicitly changed.
4. **Rotate Default Admin Password:** Change the seeded default admin password (`admin@example.com`) immediately before sharing the URL broadly.
5. **Enable Vercel 2FA:** Vercel CLI noted 2FA is not yet enabled on the account (`https://vercel.com/account/settings/authentication?setup=authenticator`).

## 7. Instructions for Future Updates

### Deploy Code Changes
```powershell
# 1. Verify frontend & backend locally
cd frontend; npx.cmd vitest run; npm.cmd run build; cd ..
cd backend; uv run ruff check .; uv run pytest -v; cd ..

# 2. Commit & push to GitHub (stage explicit files only — never .env*)
git status -s
git add <changed-files>
git commit -m "feat(scope): describe change"
git push origin main

# 3. Deploy to Vercel production
npx.cmd vercel --prod --yes
```

### Run Database Migrations Against Neon
```powershell
# Load DATABASE_URL from .env.local (never print it) and run Alembic:
cd backend
uv run alembic upgrade head
```

### Update Environment Variables
- Via dashboard: **Vercel → `shipment_automation_system` → Settings → Environment Variables**, then redeploy with `npx.cmd vercel --prod --yes`.
- Via CLI: `npx.cmd vercel env add <VAR_NAME> production` (paste value interactively so it never enters shell history).
