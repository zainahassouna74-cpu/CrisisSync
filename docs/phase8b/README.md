# Phase 8B: Cloud Provider Selection & Deployment Planning

Official-source review date: 2026-12-23.

This document is planning only. No account, resource, deployment, or paid service was created.

## Project footprint

Measured locally in Docker:

- Application image: approximately 77 MB.
- Running application container: approximately 64 MiB RAM in the local check.
- PostgreSQL container: approximately 78 MiB RAM in the local check.
- Docker host limit in the local check: about 7.675 GiB RAM.
- PostgreSQL and application require persistent data for PostgreSQL; the app itself does not need persistent local filesystem storage.
- Alembic migrations 0000/0001/0002 and the Phase 7 idempotency workflow should run against an explicitly isolated cloud-equivalent database.

## Official sources reviewed

- Render pricing: https://render.com/pricing
- Render free instances: https://render.com/docs/free
- Koyeb pricing: https://www.koyeb.com/pricing
- Koyeb overview/free Instance: https://www.koyeb.com/docs
- Koyeb Scale-to-Zero: https://www.koyeb.com/docs/run-and-scale/scale-to-zero
- Koyeb regions: https://www.koyeb.com/docs/reference/regions
- Hugging Face pricing: https://huggingface.co/pricing
- Hugging Face Spaces overview/hardware: https://huggingface.co/docs/hub/spaces-overview
- Neon pricing: https://neon.com/pricing
- Neon plans: https://neon.com/docs/introduction/plans
- Neon regions: https://neon.com/docs/introduction/regions
- Supabase pricing: https://supabase.com/pricing
- Supabase regions: https://supabase.com/docs/guides/platform/regions

## Options

### Application hosting

| Option | Zero-dollar status from official sources | Card/billing clarity | Main limits and behavior | Suitability |
|---|---|---|---|---|
| Koyeb Free Instance | Official docs say start with a free 512 MB / 0.1 vCPU / 2 GB SSD Instance. | The official pricing page is usage/billing-oriented; an explicit no-card guarantee for Free was not confirmed in the reviewed pages. | Free scales down after 1 hour idle; 1-5s deep-sleep cold start is documented for scale-to-zero generally. Docker supported. HTTPS, custom domains and Docker deploy supported according to official docs. | Primary app candidate, subject to account/card and signup eligibility confirmation. |
| Render Free web | $0 compute plan is documented. | Pricing/free docs mention automatic supplementary billing or suspension depending payment/spend settings. | 512 MB, spins down after 15 idle minutes, about 1-minute spin-up, 750 hours/workspace/month, ephemeral filesystem, bandwidth/pipeline limits. | Backup app candidate, not best for a zero-cost guarantee because DB/app billing limits and free DB expiry. |
| Hugging Face Spaces CPU Basic | CPU Basic is shown FREE, but Docker/Gradio creation is documented as requiring paid plan for Gradio/Docker Spaces; Static is free. | $9/month PRO personal plan for Gradio/Docker compute, or Team/Enterprise for org. | Default 16 GB RAM/2 vCPU/50 GB ephemeral disk; Docker/Gradio cannot be assumed free. | Not suitable for a strict $0 FastAPI Docker deployment as described. |

### Managed PostgreSQL

| Option | Official free tier | Storage/compute/availability | $0 risks |
|---|---|---|---|
| Neon Free | $0 permanent plan, no credit card stated. | 1 GB/project, 20 GB account total; 100 CU-hours/project; 5 GB egress/project; scale-to-zero 5 min; 100 projects. | Paid-plan usage beyond allowances can cost. Free Azure regions deprecated; use AWS region. |
| Supabase Free | $0; 500 MB database, 2 active projects, 5 GB egress. | Shared 500 MB RAM; paused after 1 week inactivity. | Free project pause and recovery/data availability are unsuitable for a continuously available prototype unless reactivated and tested. |
| Render Free Postgres | $0 documented. | 1 GB, 30-day expiry, grace 14 days, no backups/managed pooling. | Data is deleted after grace and $0 goal cannot provide continuity. |

## Recommendation

Primary: **Render Free web application + Neon Free PostgreSQL + GitHub**, conditional on account signup, billing, card policy and Palestine eligibility being confirmed through the provider account flows.

Reason: the approved provider choice uses Render for application hosting and Neon for PostgreSQL, with GitHub for source/deployment integration. Render free app compute is sleep-sensitive; Neon and Render limits must remain within documented free allowances.

Backup: no backup provider is selected until separately approved and verified.

Not recommended for the strict goal:

- Hugging Face Docker/Gradio because Docker/Gradio creation is documented as paid-plan gated.
- Render Free Postgres as sole database because 30-day expiry and later deletion do not support continuity.
- Supabase Free as sole database unless pausing/reactivation is acceptable and 500 MB is sufficient.

## $0 and Palestine/eligibility caveats

The official pages reviewed do not provide a definitive, provider-wide statement that every individual in Palestine can register, or that Koyeb/Render/Hugging Face require no card. Availability and sanctions/payment/KYC rules can change and may differ by account, region or card issuer.

Therefore:

- Do not assert $0 or registration availability for Palestine until the actual signup/account/billing flow is tested with the project's authorized account owner.
- Koyeb card requirement is not conclusively verified from the reviewed official pricing/docs; the free Instance may still require billing identity/card or regional eligibility.
- Neon states no credit card for Free, but paid-plan features can incur charges and account eligibility remains provider/account dependent.
- Supabase and Render free plans may have billing or payment-method interactions and usage limits; configure spend/billing alerts and never rely on automatic paid conversion.

## Zero-cost control rules

1. No paid plan or paid database/app compute.
2. Set spend/billing notifications and hard limits where the provider supports them; verify that a limit is actually enforceable.
3. Do not enable add-ons, replicas, backups, storage, GPUs or extra regions.
4. Keep only one app/database instance.
5. Verify database expiry/pause policy and export/migration procedure.
6. Confirm that Render/Neon/GitHub signup and billing are truly zero-cost and suitable before deployment.
7. If a provider requires a card or risks automatic overage billing, treat it as not approved for this project's $0 requirement.

## Deployment plan

### Pre-deployment

- Select provider/account and verify:
  - Palestine registration and payment/KYC eligibility.
  - Free tier remains genuinely $0.
  - No card requirement or automatic paid upgrade is hidden.
  - Docker/FastAPI support and HTTPS.
- Create no resources before approval.
- Use a fresh cloud database; never import original/demo SQLite or backups.

### Environment

- `APP_ENV=production`
- `PORT` assigned by provider
- `DATABASE_URL` PostgreSQL URL using psycopg and TLS
- `SESSION_SECRET` >=32 characters
- `CORS_ALLOWED_ORIGINS` explicit HTTPS origin(s)
- `TRUST_PROXY_HEADERS` only behind a trusted proxy configuration
- `LOCAL_BACKUPS=0`

No secrets in Git, image or public PWA cache.

### Migrations

- Render Free web services do not support the paid-only Pre-Deploy Command. Run Alembic 0000→0001→0002 locally from an isolated, approved environment against the exact Neon target URL after owner approval and target verification. Do not run migrations automatically at application startup.
- Alternatively, use an explicitly approved migration job mechanism outside the Free app service where available; this must not depend on a paid Render feature for this project.
- Verify `alembic_version` and `idempotency_requests`.
- Do not run migrations against protected project databases/backups.
- For a future rollback, snapshot/export and test 0002→0001/0000 downgrade on a disposable copy only.

### Synthetic data

Use a separate synthetic seed script/database. Do not copy original, demo or backup SQLite files or secrets.

### Health and readiness

- Liveness: `/api/health`.
- Readiness: `/api/ready` (database `SELECT 1`) behind startup/migrations.
- Docker health check should use liveness or readiness according to the platform; readiness should not depend on local SQLite.

### Security

- HTTPS by platform.
- CSP and security headers as in [backend/guard.py](../../backend/guard.py).
- TLS PostgreSQL.
- Secret store/environment variables.
- Shared ingress rate limiting for replicas if/when deployed.
- PWA shell may be cached; API responses and internal pages must not be cached.

## Offline/cold-start effects

- Koyeb Free scale-to-zero idle period is 1 hour; startup/deep-sleep generally 1-5 seconds according to Koyeb Scale-to-Zero docs.
- Render Free spin-down is 15 minutes idle and spin-up can take about one minute.
- Neon DB may scale to zero after 5 minutes on Free and cold-starts may add latency.
- IndexedDB queues must retain drafts; a cold start can delay the first successful request and cannot be presented as immediate delivery.
- Citizens must see "not confirmed" and emergency guidance remains separate from the app.

## Remaining verification

The following cannot be confirmed from official pricing/documentation alone:

- whether Koyeb Free signup requires a card or payment identity;
- whether an individual located in Palestine can successfully register and deploy;
- current provider-specific account eligibility and sanctions/payment/KYC restrictions;
- whether providers' current $0 service remains available to the specific account after signup.

These must be confirmed with the account owner/provider account flow before deployment. No account was opened for this planning phase.
