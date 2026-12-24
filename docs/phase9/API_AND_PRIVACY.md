# Phase 9 API and privacy notes

## New API surfaces

- `POST /api/incidents`: now accepts a public report without `access_code` or citizen risk ratings; legacy callers that still send a camp code remain compatible during the transition. It requires the existing client idempotency key for the new UI and applies request validation, a hidden honeypot field, body limits, and per-process rate limiting.
- `GET /api/org/clusters`: returns only clusters matching the signed-in organization's authorized camps and specialties. It omits reporter identity and contact fields.
- `POST /api/org/clusters/{id}/claim`: claims a verified, eligible member with the existing atomic claim constraints.
- `GET /api/org/clusters/{id}/timeline`: returns safe status/risk/claim events without history notes or staff ids.
- `GET /api/notifications`, `POST /api/notifications/{id}/read`, `POST /api/notifications/read-all`: account-scoped notification operations.
- Contact is separate: `/api/org/incidents/{id}/contact` requires the organization's active claim; `/api/coordinator/incidents/{id}/contact` requires coordinator authorization for that camp.
- `POST /api/coordinator/clusters/{cluster_id}/split/{incident_id}` detaches a wrongly linked report while retaining the report and its history; a reason is required and logged. Category corrections also require a reason.

## Personal data handling

Contact fields are optional. If supplied, they are Fernet-encrypted before database persistence. The service fails closed if `PII_ENCRYPTION_KEY` is absent or malformed. `REPORTER_HASH_KEY` is a distinct HMAC secret; if omitted, the encryption key is used as a compatibility default. Production should set both as separate secrets before enabling real contact collection. No real-person data should be submitted to this academic instance.

Offline drafts explicitly drop contact name, phone, and camp access code before writing IndexedDB. API responses are no-store and Service Worker API caching is disabled. Tracking references remain bearer-like secrets and are shown only to the submitting browser or whoever has the reference.

## Operational boundary

Rate limiting is per process and does not replace an edge-wide distributed limiter. Public intake is not suitable for real emergency service until abuse controls, secret rotation/backup, privacy review, monitoring, accessibility review, and operational availability have been separately approved.
