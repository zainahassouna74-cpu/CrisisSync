# Phase 9 database design (local, additive)

Migration `0003_phase9_intelligence` extends the existing schema. It does not rename, delete, or rewrite existing rows. Existing camp, incident, user, organization, coordination, history, and idempotency keys remain valid.

## Additions

- `incidents.area`, `problem_location`, `occurred_at`: non-personal report context.
- `incidents.reporter_name_enc`, `reporter_phone_enc`, `reporter_demo_id_enc`, `reporter_residence_area_enc`: Fernet ciphertext only. Raw values are not included in API list models, tracking, IndexedDB, or Service Worker cache.
- `incidents.reporter_key`: HMAC derived with `REPORTER_HASH_KEY` for estimated distinct contact counts. No raw contact is used for analytics.
- `incidents.risk_score`, `risk_level`, `risk_explanation`: deterministic per-report support output.
- `incident_clusters`: one operational issue cluster; keeps first/last report time, count, dynamic risk, and optional responsible organization.
- `incident_cluster_members`: one-to-one membership for each report, with manual/system provenance and similarity.
- `risk_score_history`: append-only score snapshots for clusters.
- `notifications`: per-user events with unique dedupe key and read timestamp.

Existing `incident_history` remains the status and internal audit timeline. Authorized contact reads append a status-neutral access event with the actor id and no contact values. The public tracking endpoint continues returning only status and time; it never returns notes, actor ids, contact data, or organization identity.

## Relationship view

```mermaid
erDiagram
  CAMPS ||--o{ INCIDENTS : contains
  INCIDENT_CLUSTERS ||--o{ INCIDENT_CLUSTER_MEMBERS : groups
  INCIDENTS ||--o| INCIDENT_CLUSTER_MEMBERS : retained_as
  INCIDENT_CLUSTERS ||--o{ RISK_SCORE_HISTORY : records
  INCIDENT_CLUSTERS ||--o{ NOTIFICATIONS : relates
  INCIDENTS ||--o{ NOTIFICATIONS : relates
  USERS ||--o{ NOTIFICATIONS : receives
  HUMANITARIAN_ORGS ||--o{ INCIDENT_CLUSTERS : coordinates
```

## Migration safety

The migration adds nullable report columns and new tables. Local migration verification used a newly named temp SQLite database and reached `0003_phase9_intelligence` (20 tables). Neon is still at `0002_phase7_idempotency`; this migration has not been applied to Neon, and Render has not been updated.
