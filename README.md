# CrisisSync

A cloud-based academic prototype for camp incident reporting and response coordination.

## Current status — Phase 9 local review

Phase 9 is implemented locally and is not deployed. The live Render application was observed on Phase 8. Do not run migration `0003_phase9_intelligence`, seed, push, or deploy without the release approval. Migration 0003 passed isolated SQLite and PostgreSQL 16 checks on the current code, including preservation of a legacy incident row. No Neon or Render state was changed.

The current citizen form uses code-less intake, optional encrypted contact, context fields, and synthetic-only guidance. Legacy category values remain accepted by the API; the citizen UI hides the duplicate legacy `Water` and `Flood` options. Clustering and risk scoring are heuristic decision support. See [docs/phase9](docs/phase9/) and [PHASE_9_REPORT.md](PHASE_9_REPORT.md) for measured results and limits.

Latest verified checks: `tests/test_database_safety.py` passed 6/6 and Phase 9 NLP/intake/UI/seed tests passed 21/21. PostgreSQL 16 isolated migration passed. `tests/test_phase9_http_intake.py` did not complete in two bounded attempts and remains the key verification blocker; earlier API/security results predate the latest PII additions. Browser review found the deployed site is still Phase 8. Do not enter real personal data.

## Run locally

From the CrisisSync folder, with Python 3.11 or later:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m backend.seed
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload
```

Open http://127.0.0.1:8000 . API documentation is at http://127.0.0.1:8000/docs .

The seed command creates 50 synthetic incidents and local demo users. Camp access code is `DEMO-CAMP`. Username `coordinator` or `response`, password `DemoOnly123!`. These credentials are public and for local demonstrations only. Do not seed them into a public deployment. The seed skips existing databases with camps.

## Demonstration

Submit a report as a resident and save its tracking reference. Sign in as coordinator, verify the report, select its priority and assign it to the response team. Sign in as response to mark it in progress and resolved. Sign in as coordinator to close it. Track the reference from the tracking tab.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Tests use an isolated temporary SQLite database selected by `tests/conftest.py`; `APP_ENV=test` requires an explicit `DATABASE_URL` and the default `crisissync.db` is prohibited in test mode. Do not run pytest or browser smoke scripts with the original or backup databases.

Browser smoke scripts set their own temporary or independent demo `DATABASE_URL`. Alembic migrations are blocked for `crisissync.db`, existing demo databases and `backups/` unless an explicit protected-migration override is set. The override is only for reviewed, approved operations and should not be used for routine runs.

## Architecture

Browser → FastAPI Docker web service on Render → Neon PostgreSQL. Local development defaults to SQLite. Set `DATABASE_URL` to a PostgreSQL connection URL using the psycopg driver and TLS. Set a strong random `SESSION_SECRET` in the hosting platform's secret store. Never commit credentials.

The API exposes POST and GET /api/incidents, GET/PUT/DELETE /api/incidents/{id}, login, team listing, and a limited public tracking endpoint. Coordinators can manage their camp's reports. Teams can advance only assigned work.

## Historical Phase 8A local container preparation

Docker and Docker Compose were used for local PostgreSQL preparation. The completed isolated Docker/PostgreSQL result is recorded below; it does not involve Render or the Neon production database.

Build configuration:

```powershell
docker compose -f compose.yaml config
docker compose -f compose.yaml build
docker compose -f compose.yaml up postgres
docker compose -f compose.yaml --profile migration run --rm migrate
docker compose -f compose.yaml up app
```

The Compose PostgreSQL port is isolated on host port `5433`. Application port `8000` is configurable through `PORT`. The app container runs without root. Do not run migrations against project databases or backups. Use only a fresh isolated cloud-equivalent database or an explicitly approved temporary copy.

Production should set `APP_ENV=production`, `DATABASE_URL` with TLS, and `SESSION_SECRET`. `CORS_ALLOWED_ORIGINS` can remain empty because the UI and API are served from the same origin. Render provides HTTPS; the service worker requires HTTPS for PWA behavior.

## Existing Render deployment (Phase 8)

The root `render.yaml` defines the existing Dockerfile as one Frankfurt Free web service on branch `main`, with `/api/ready` as the health check. Connect the GitHub repository `zainahassouna74-cpu/CrisisSync` and create the Blueprint from the Render Dashboard. This file does not create a service until you approve the Blueprint in Render.

Set or confirm these service environment variables:

| Key | Value |
| --- | --- |
| `APP_ENV` | `production` |
| `DATABASE_URL` | Neon **pooled** PostgreSQL URL using the `psycopg` driver and `sslmode=require`; enter it as a secret in Render |
| `SESSION_SECRET` | Random secret of at least 32 characters; Render Blueprint generates it |
| `PII_ENCRYPTION_KEY` | Fresh Fernet key, stored only in Render's secret store |
| `REPORTER_HASH_KEY` | Separate random HMAC key, stored only in Render's secret store |
| `CORS_ALLOWED_ORIGINS` | Empty for same-origin UI and API |
| `TRUST_PROXY_HEADERS` | `1` behind Render's trusted proxy |
| `LOCAL_BACKUPS` | `0` |
| `PORT` | Render supplies this automatically |

Neon migrations and synthetic seed have already been completed; do not run either during application startup or deployment. Free web service filesystems are ephemeral and services can spin down while idle, so SQLite and local backups are not suitable for deployed data. The application uses Neon for persistent data. Render documents Free as intended for testing, hobby projects, or previews rather than production guarantees.

The current `camps` schema has no separate identifier column, so public camp identifiers are stored with the display name (for example, `مخيم جباليا — JAB-01`). Keep the independent camp access codes secret. The Neon camp update, rotation, and seed scripts write generated codes only to `%LOCALAPPDATA%\CrisisSync\camp_access_codes.txt`; they never print code values. The rotation file puts each raw token on its own line for safe copying. Incident data and dashboard statistics remain synthetic academic demonstration data.

The Neon camp rename has been completed transactionally while preserving all five camp IDs and existing relations. Render was verified after deployment; one explicitly synthetic report was submitted and tracked successfully. Neon counts after that smoke test are 5 camps, 151 incidents, and 498 incident-history records. This test report is retained in the synthetic dataset. Focused local tests passed (7); the full suite did not complete because an existing TestClient request hung under Python 3.14.8, so no full-suite pass is claimed. Local SQLite databases and backups were not modified.

### Phase 8A actual local Docker/PostgreSQL result

Docker Desktop and Docker Compose completed an isolated `crisissync_phase8a` build using the local `postgres:16-alpine` image and an approved `python:3.11-slim` pull. The application container is non-root and passed `/api/health` and `/api/ready`; migrations 0000 through 0002 reached `0002_phase7_idempotency` on fresh isolated PostgreSQL. Synthetic display data was loaded only into that isolated database.

PostgreSQL checks completed for health/readiness, idempotency replay/conflict, concurrent claims, organization permissions and a raw-disconnect retry after commit. A PostgreSQL coordination-link race was found and fixed; the rerun returned one claim success and one conflict as intended.

PWA/Service Worker HTTPS behavior was not claimed from the local HTTP Compose origin; HTTPS remains an external deployment requirement.

### Render migration limitation

Render documents database migrations as an optional pre-deploy command, but that command is available only on paid web/private/background services and is not available to Render Free web services. Phase 8C.2 therefore does not use Pre-Deploy Command: migrations are run locally from an explicitly isolated approved environment against the exact Neon target after owner approval and verification. No migration runs in application startup.

## Phase 8B provider planning

Phase 8B is planning only. Official-source comparison and the adopted Render Free web application + Neon Free PostgreSQL primary pair are documented in `docs/phase8b/`. GitHub is the source-control/repository layer for the deployment workflow. Hugging Face Docker/Gradio is not a strict-$0 candidate from the reviewed official documentation, and Supabase/Render free databases have pause or expiry constraints.

## Repository and secret-safety status

This workspace is currently not a Git repository. It has no `.git` directory, tracked files or existing Git history/remotes to audit. Do not upload SQLite databases or backups: `.gitignore` and `.dockerignore` exclude them, and the `.env.example` file contains placeholders only. A real Git repository should be initialized and reviewed before GitHub upload.

Safe upload candidate areas: application/backend and web source, Alembic configuration and migrations, requirements/manifests, Docker/Compose preparation files, tests, and documentation intended for the repository. Excluded: databases/backups, `.venv`, `.env`/real environment files, caches/logs/temp files and local previews.

Registration availability and card/billing requirements for Palestine are not conclusively verified by provider documentation alone and must be tested through the provider account flow. No account or cloud resource is created by this repository.

## Priority

The suggested score is a weighted sum of severity (30%), urgency (25%), impact (20%), vulnerability (15%) and escalation risk (10%), each from 1 to 5. Thresholds are 2.5 for Medium, 3.5 for High and 4.5 for Critical. Immediate danger suggests Critical. Coordinators review and approve priority.

## Phase 6A duplicate review

The coordinator-only duplicate review uses a local, adjustable rules-based text similarity score. Arabic text is normalized for diacritics, tatweel, whitespace and common letter variants. Candidate comparison is limited to the coordinator's camp and does not expose tracking references. Confirm/reject decisions are recorded as internal incident-history notes using the existing schema; they are not public tracking data. This phase is not an ML/AI model and makes no automatic merge, delete, reject or priority change.

## Phase 6B humanitarian coordination

Humanitarian organizations are separate synthetic accounts with organization memberships, specialties and authorized camps. A coordinator can approve Verified incidents for coordination; eligible organizations can claim a Verified incident only if no executive claim or confirmed coordination ID claim is active. Claims use atomic transactions and database unique partial indexes, and conflict is returned as HTTP 409. The existing response-team `assigned_to` workflow remains separate. Release/reassignment requires coordinator approval. No incident or tracking reference is merged or deleted.

Alembic is used for this schema phase. Do not run migrations against the original or existing demo databases. Test migrations only on temporary copies or the independent `crisissync_demo_phase6b.db`. PostgreSQL execution has not been verified in this environment.

## Phase 7 offline reporting

The resident report interface may be installed as a lightweight PWA and can retain report drafts and an approved submission queue in IndexedDB while offline. The queue sends with an `Idempotency-Key`; the server derives an opaque 64-character tracking identifier from that key and existing incident/unique constraints prevent replay duplication. No passwords, staff session tokens or internal organization/coordination responses are stored offline. The app shell may be cached by the service worker, but API/sensitive responses are not cached. Offline operation requires HTTPS in deployment and cannot guarantee synchronization across browsers or after all application closures.

## Production-ready idempotency

Report submission idempotency is stored in the independent `idempotency_requests` table (key hash, payload hash, incident reference, status and timestamps/minimal response tracking reference). The raw key and sensitive report payload are not stored. Tracking identifiers are generated independently and are not derived from the idempotency key. Incident creation and idempotency success are committed atomically. Legacy `idem-...` tracking identifiers remain readable and replay-compatible when the request key is reused with the same report payload.

Migration 0002 is for isolated temporary databases only under the current approval. SQLite upgrade/downgrade has been tested on temporary copies; PostgreSQL execution is not available locally and remains a required Phase 8 verification item, not a claimed pass.

## Azure deployment plan

1. Create an Azure resource group and configure a budget alert in Cost Management.
2. Create Azure Database for PostgreSQL Flexible Server and restrict network access. Check region-specific prices and student-credit eligibility first.
3. Build the Docker image and push it to an Azure Container Registry or another supported private registry.
4. Deploy to Azure Container Apps with HTTPS ingress targeting port 8000, database and session secrets, and a scale rule. Verify the application can reach PostgreSQL securely.
5. Provision a coordinator, response accounts and camp codes securely. Production provisioning is still required. Do not use the demo seed on a public service.
6. Verify HTTPS, access controls and the full lifecycle. Capture Azure usage and budget screenshots. Check managed database backup settings and retention. Configure and test restoration.
7. Estimate costs for 100 and 10,000 users with the Azure pricing calculator. Remove unused resources after the demonstration.

## Limitations

This is an academic prototype. Public deployment needs secure account provisioning, login and access-code rate limiting, operational logging, database migrations and a reviewed backup and recovery procedure. Public tracking references act as secrets and should be protected. Do not collect real personal data. The system does not replace emergency services.

Course requirements and the proposal are in `docs/`.

## Phase 9 local development (not deployed)

The Phase 9 work extends the existing API and UI. Citizen intake can now be tested without a camp access code or resident-entered severity factors. Existing API callers and older incident categories remain accepted while the UI changes. The new database revision is `0003_phase9_intelligence`; it passed on isolated temporary SQLite and PostgreSQL 16. Do not run it on Neon until approved.

Arabic classification and clustering use transparent normalization, domain rules, word/character similarity, same-camp/category/area/landmark checks, and a 72-hour window. These are heuristic decision-support features, not a trained ML system. Synthetic evaluation artifacts are under `docs/phase9/`.

Optional contact values are encrypted with Fernet before storage. Contact intake fails closed unless `PII_ENCRYPTION_KEY` is configured. Set a separate random `REPORTER_HASH_KEY` for keyed deduplication. Store both only in the platform secret store; never place actual values in `.env.example`, Git, or screenshots. Offline IndexedDB intentionally omits names, phone numbers, and access codes. This academic deployment must not receive real personal data and is not an official emergency service.

The Phase 9 code and schema are local only. Render and Neon remain on the Phase 8 deployment until review and explicit migration/deployment approval. The Blueprint now has auto deploy disabled and lists both Phase 9 secrets as unsynced required settings; no secret values are stored here.

For release preflight, `python scripts/verify_neon_readonly.py` opens a masked local dialog and performs read-only target, TLS, revision, table, and count checks. It never migrates unless explicitly invoked with `--migrate --backup-ref <restore-point-id>` after owner approval. It does not seed data.


## Provisioning a separate deployment database

With DATABASE_URL and SESSION_SECRET set securely in your shell or deployment environment, run `python -m backend.provision` from the project root to create a camp and its staff accounts interactively. Run this from a trusted environment with database access. For Azure, use the same database and secret as the deployed application. The demo seed is separate and must not be run against a public database.

The example environment file is documentation only. The application reads environment variables directly.

## Account settings (local Phase 9)

Coordinator, response-team, and organization portals share profile, account, security, notification, and logout controls. Account edits require the current password; password changes require a 12-character minimum with mixed case, a number, and a symbol. Password hashes use the existing PBKDF2-SHA256 implementation. Rotating the account session version invalidates prior bearer sessions; authentication uses bearer tokens and does not use cookies. Security events record event type and changed field names only, never credentials. Migration `0004_account_security` adds the optional profile name, session version, and account security audit table. It is local and must not be applied to Neon until separately approved. The in-process rate limiter remains per process.

## Local backups and security

With the local SQLite database, backups run at application startup and every hour while the application remains running. Seven recent copies are retained in backups/. Run `python -m backend.backup` for an immediate copy. Backups contain database contents and must be protected. They are not encrypted by this script.

Production uses Azure PostgreSQL managed backups. No Azure backup or budget alert has been activated yet. See docs/Azure_Deployment_Checklist.md for deployment and recovery checks. The local rate limiter is per process. Configure shared ingress rate limits before exposing the service publicly.
