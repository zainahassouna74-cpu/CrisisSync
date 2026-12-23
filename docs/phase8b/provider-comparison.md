# Provider comparison

Source review date: 2026-12-23.

## Application options

### Koyeb

- Official overview says a free Instance is 512 MB RAM, 0.1 vCPU and 2 GB SSD.
- Official Scale-to-Zero docs say the Free Instance sleeps after 1 hour idle; deep-sleep cold start is generally 1-5 seconds.
- Official docs support Docker and FastAPI-style Python web services.
- HTTPS/custom domains and Docker deploy are documented.
- Official pricing says $29/month Pro + compute, so long-term $0 cannot be guaranteed unless Free remains available and within limits.
- Card/billing and Palestine eligibility were not conclusively verifiable from reviewed official pages.

### Render

- Official pricing lists a free web compute plan at 512 MB.
- Official free docs say a free web service spins down after 15 idle minutes and spin-up is about one minute.
- Docker and managed TLS/custom domains are available according to Render pricing/docs.
- Free web bandwidth/build limits can lead to suspension or supplementary billing depending payment/spend settings.
- Free Postgres is 1 GB, expires 30 days after creation and can be deleted after the grace period.
- This is not suitable for a durable $0 Postgres-backed deployment.

### Hugging Face Spaces

- CPU Basic is listed free, but official Spaces overview says Gradio/Docker compute Spaces require a paid plan to create; static Spaces are free.
- Paid plan appears at $9/month personal PRO for the capabilities described.
- Not suitable for the strict $0 FastAPI Docker application goal.

## Database options

### Neon

- Free permanent $0 plan with no credit card stated on official pricing.
- Free: 1 GB/project, 20 GB account total, 100 CU-hours/project, 5 GB egress/project.
- Scale-to-zero after 5 minutes on Free.
- Paid usage can cost and should be budget-capped/monitored.
- Good technical database fit for PostgreSQL/Alembic.

### Supabase

- Free $0 plan: 500 MB database, 5 GB egress, 2 active projects.
- Free projects pause after 1 week inactivity.
- Not suitable for uninterrupted $0 prototype without pausing/reactivation tradeoffs.

### Render Postgres

- Free 1 GB plan is not durable: expires 30 days after creation and may be deleted after 14-day grace.
- No backups and no managed pooling on free plan.

## Final selection

Primary candidate: **Render Free web application + Neon Free PostgreSQL + GitHub**.

No backup provider is adopted until separate approval and account/billing verification.

This is a recommendation subject to account/card/Palestine eligibility confirmation and provider limit changes. It is not approved as guaranteed $0 until the actual account flow proves it.
