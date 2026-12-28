# Cloud deployment

**Chosen platform: Render + Neon, both on free plans.** The course names AWS, Azure or Google Cloud. The team reports that the instructor approved Render on 22 December 2026; keep that approval in writing with the submission. Azure steps are at the end as an alternative.

**Nothing in this guide has been run on the live service by this version.** Tick each step only after you do it and see the result.

## 1. Prepare the secrets

```bash
docker compose run --rm app python -m backend.manage new-secrets
```

Store the three values in a password manager. If the live database must keep old encrypted contact data, keep the existing `PII_ENCRYPTION_KEY`; a new key cannot read it.

## 2. Prepare the database

Choose one.

**A. Fresh database (recommended for the demo).** In Neon, create a new database, for example `crisissync_v2`. The old one stays untouched as your way back.

**B. Upgrade the existing database.** First create a Neon branch of it as a restore point. The migration converts all old data in one transaction and has no automatic downgrade. The website is unavailable between this step and step 3, because the old code cannot use the new tables.

Then, from your computer, with the Neon **direct** link (not the pooled one):

```bash
docker compose build app
docker compose run --rm --no-deps -e DATABASE_URL='postgresql://...?sslmode=require' app alembic upgrade head
```

For option A, load the synthetic data (75 incidents, 452 reports):

```bash
docker compose run --rm --no-deps -e APP_ENV=production -e DATABASE_URL='...' -e SESSION_SECRET='...' -e REPORTER_HASH_KEY='...' -e PII_ENCRYPTION_KEY='...' -e DEMO_PASSWORD='...' app python -m backend.manage seed-demo --allow-production
```

For option B, refresh old scores with the new model using the same command with `rescore` instead of `seed-demo --allow-production`, and create an administrator with `create-admin` plus `-e ADMIN_USERNAME=... -e ADMIN_PASSWORD=...`.

Use the **same three secrets** here and in Render. Use a strong demo password and do not publish it.

## 3. Deploy on Render

1. Push the repository to GitHub. `render.yaml` keeps automatic deployment off.
2. In the service's Environment page, set `DATABASE_URL` (Neon pooled link with `sslmode=require`), `SESSION_SECRET`, `REPORTER_HASH_KEY` and `PII_ENCRYPTION_KEY`. Each of the first two secrets needs 32 characters or more.
3. Press **Manual Deploy**.
4. Check `https://YOUR-SERVICE.onrender.com/api/ready`. It must show `0007_registration`.
5. Submit one synthetic report, track it, sign in, and open the statistics page.

If it fails: roll back to the previous deploy in Render, and for option B also restore the Neon branch.

## 4. Automatic backup (the chosen cloud feature)

- **Neon** keeps a restore window of up to 6 hours on the free plan.
- **`.github/workflows/backup.yml`** runs daily: it dumps the database, restores the dump into a temporary database to prove it works, encrypts it, and keeps it 14 days. Add the repository secrets `BACKUP_DATABASE_URL` (direct link) and `BACKUP_PASSPHRASE`, then run it once from the Actions tab and take a screenshot.

To restore: download the file, then `gpg --decrypt backup.dump.gpg > backup.dump` and `pg_restore --no-owner --clean --if-exists -d "NEW_DATABASE_LINK" backup.dump`.

## 5. Monitoring and budget alert

- **Usage:** Render dashboard → service → Metrics, and Billing → Included usage. Neon console → project → Monitoring. Take the required screenshots.
- **Budget alert:** Render emails you when you approach a free usage limit. Neon's dollar alert (80% and 100% of a threshold) is documented for paid organizations; check whether your account shows it under Billing. If neither gives you a budget-alert screenshot, ask the instructor what she accepts for a zero-cost project.

## 6. Monthly cost estimate

Prices checked on 26 December 2026 from [Render](https://render.com/pricing) and [Neon](https://neon.com/pricing). Check them again before you submit.

| | 100 users | 10,000 users |
| --- | --- | --- |
| Assumed use | 10 visits each, 100 KB per visit: 0.1 GB | 20 visits each, 100 KB per visit: 20 GB |
| Render workspace | Hobby: $0 | Pro (autoscaling, 25 GB included): $25 |
| Compute | Free, 512 MB: $0 | 2 servers of 1 CPU and 2 GB at $25: $50 |
| Database compute | Free, 100 CU-hours: $0 | 0.5 CU x 730 h x $0.106: $38.69 |
| Database storage | Free, 1 GB: $0 | 5 GB x $0.35: $1.75 |
| **Total** | **$0** | **about $115** |

Two servers are for availability, not speed: in a local test, one process answered 157 dashboard requests per second.

## Alternative: Microsoft Azure

Not tested. Check student-credit eligibility and prices first; a budget alert does not stop spending.

| Need | Azure service |
| --- | --- |
| Compute and HTTPS | Container Apps, external ingress on port 8000, minimum 1 replica |
| Database and backup | Database for PostgreSQL, Flexible Server (built-in automatic backups) |
| Image | Container Registry, or a public image on GitHub Packages |
| Monitoring and budget | Azure Monitor, and Cost Management budget alerts |

Set the same environment variables, with `APP_ENV=production` and `TRUST_PROXY_HEADERS=1`. Run the migration and seed commands from section 2 with the Azure link. Delete the resource group after the course.
