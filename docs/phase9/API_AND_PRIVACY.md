# Phase 9 API and privacy notes

## New API surfaces

- `POST /api/incidents`: now accepts a public report without `access_code` or citizen risk ratings; legacy callers that still send a camp code remain compatible during the transition. It requires the existing client idempotency key for the new UI and applies request validation, a hidden honeypot field, body limits, and per-process rate limiting.
- `GET /api/org/clusters`: returns only clusters matching the signed-in organization's authorized camps and specialties. It omits reporter identity and contact fields.
- `POST /api/org/clusters/{id}/claim`: claims a verified, eligible member with the existing atomic claim constraints.
- `GET /api/org/clusters/{id}/timeline`: returns safe status/risk/claim events without history notes or staff ids.
- `GET /api/notifications`, `POST /api/notifications/{id}/read`, `POST /api/notifications/read-all`: account-scoped notification operations.
- Contact is separate: `/api/org/incidents/{id}/contact` requires the organization's active claim; `/api/coordinator/incidents/{id}/contact` requires coordinator authorization for that camp. Successful contact reads write a status-neutral `incident_history` audit event with the account id and no contact values.
- `POST /api/coordinator/clusters/{cluster_id}/split/{incident_id}` detaches a wrongly linked report while retaining the report and its history; a reason is required and logged. Category corrections also require a reason.

## Personal data handling

Contact fields are optional. Name, phone, synthetic citizen identifier, and broad residential area are Fernet-encrypted before database persistence. Report area and problem landmark remain separate, non-personal context fields. The service fails closed if `PII_ENCRYPTION_KEY` is absent or malformed. A phone or synthetic identifier also requires a separately configured `REPORTER_HASH_KEY`; the encryption key is never reused for reporter HMAC. No real-person data should be submitted to this academic instance.

Offline drafts explicitly drop name, phone, synthetic identifier, residential area, and camp access code before writing IndexedDB. API responses are no-store and Service Worker API caching is disabled. Tracking references remain bearer-like secrets and are shown only to the submitting browser or whoever has the reference.

## Operational boundary

Rate limiting is per process and does not replace an edge-wide distributed limiter. Public intake is not suitable for real emergency service until abuse controls, secret rotation/backup, privacy review, monitoring, accessibility review, and operational availability have been separately approved.
