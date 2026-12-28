# Architecture

## Components

```mermaid
flowchart LR
  citizen["Citizen's phone"] & staff["Institutions, municipalities, coordinators, admin"] -->|HTTPS| render
  subgraph render["Render (Docker container)"]
    web["Website files"] --- api["FastAPI REST API"]
    api --- model["Risk model (ml/model.json)"]
  end
  api -->|TLS| neon[("Neon PostgreSQL")]
  github["GitHub"] -->|manual deploy| render
  github -->|daily encrypted backup + restore test| neon
```

| Component | Why |
| --- | --- |
| Website | Plain HTML, CSS and JavaScript. The first visit downloads about 25 KB, for weak and expensive connections |
| API in a container | The same image runs on a laptop, on Render, or on Azure |
| Risk model | A JSON file of weights. The server needs no machine-learning library and used 72 MB of memory in our test |
| PostgreSQL | Row locks and unique indexes are what prevent two institutions from owning one incident |

**Cloud roles.** Provider: Render and Neon. Consumer: citizens and institutions. Owner of the application and data: the project team. **Delivery model:** we use PaaS and offer SaaS. **Deployment model:** public cloud.

## What happens when a report arrives

`services/intake.py`, in one database transaction:

1. Lock the camp, so two reports arriving together are grouped one after the other.
2. If this is a retry of the same submission, return the saved report.
3. Hide long numbers in the text, encrypt name, ID and phone, and compute the reporter fingerprint.
4. Detect the category (if not chosen), risk level and immediate danger.
5. Join a matching active incident, or create a new one.
6. Recalculate the priority, write the history, notify staff, and commit.

A report joins an incident only if **all** agree: same camp, same category, same neighborhood, similar landmark, similar text, within 72 hours. Near matches and matches with a *resolved* incident are never merged; the coordinator sees a suggestion and can move the report or reopen the incident.

## Lifecycle and ownership

```mermaid
stateDiagram-v2
  [*] --> Submitted
  Submitted --> InProgress: institution claims
  UnderReview --> InProgress: institution claims
  Submitted --> UnderReview: coordinator starts review
  Submitted --> Open: verify
  UnderReview --> Open: verify
  Submitted --> Rejected
  UnderReview --> Rejected
  Open --> Rejected
  Open --> InProgress: institution claims
  InProgress --> Open: release approved
  InProgress --> Resolved: owner resolves
  Resolved --> Closed: coordinator closes
  Resolved --> Open: reopen
  Closed --> Open: reopen
  Rejected --> Open: reopen
```

Only the incident has a status. A report shows its incident's status, so linked citizens can never see conflicting results.

An institution can start before the coordinator confirms, so help is not delayed. The separate `verified` mark shows whether the coordinator has confirmed the incident.

Two protections keep one owner per incident: the claim locks the incident row, so a second institution waits and then receives `409 Conflict`; and the unique index `uq_one_owner_per_incident` refuses a second active claim inside the database itself.

## Database

```mermaid
erDiagram
  camps ||--o{ landmarks : has
  camps ||--o{ incidents : contains
  camps ||--o{ users : "coordinator of"
  camps ||--o{ institution_camps : covered_by
  institutions ||--o{ institution_camps : covers
  institutions ||--o{ institution_categories : follows
  categories ||--o{ institution_categories : ""
  categories ||--o{ incidents : ""
  institutions ||--o{ users : employs
  incidents ||--|{ reports : "groups"
  incidents ||--o{ claims : "owned through"
  institutions ||--o{ claims : makes
  incidents ||--o{ status_history : ""
  incidents ||--o{ score_history : ""
  incidents ||--o{ notifications : ""
  users ||--o{ notifications : receives
  users ||--o{ audit_log : ""
  incidents {
    int id PK
    string status
    string base_level
    bool immediate_danger
    float base_score
    int distinct_reporters
    float repetition_bonus
    float priority_score "0 to 10"
    string risk_explanation
    datetime scored_at
  }
  reports {
    int id PK
    string tracking_ref UK "random"
    int incident_id FK
    text name_enc "encrypted"
    text citizen_id_enc "encrypted"
    text phone_enc "encrypted"
    string reporter_key "HMAC"
    string predicted_level "never changed"
    string corrected_level "human"
  }
  claims {
    int id PK
    int incident_id FK "unique while active"
    int institution_id FK
    string status
  }
  users {
    int id PK
    string role
    int camp_id FK "coordinator only"
    int institution_id FK "institutions only"
  }
```

An account belongs to one institution (`users.institution_id`), and a report to one incident (`reports.incident_id`), so no separate membership tables are needed. A database rule guarantees every role has its scope.

## Roles

| Action | Citizen | Organization / Municipality | Coordinator | Admin |
| --- | --- | --- | --- | --- |
| Submit and track own report | yes | | | |
| See incidents | | organizations: whole Strip; municipalities: own area | in own camp | all, read only |
| Choose the kinds of problems to follow | | yes | | |
| Claim, start, resolve, ask for release | | organizations: any problem; municipalities: municipal services | | |
| Read report text, name and phone | | current owner only, logged | own camp, logged | text only |
| Verify, reject, close, reopen, correct, move reports, decide releases | | | own camp | |
| Delete a report (reason required, logged) | | | own camp | yes |
| Know which institution owns an incident | | only itself | yes | yes |
| Statistics, approving new institutions | | | | yes |
| Users, institutions, camps, categories, audit log | | | | yes |

Following a kind of problem decides notifications and the first list; it does not hide other problems. The wrong role receives 403; something outside the user's area receives 404, so its existence is not revealed.

## API

| Method and path | Purpose |
| --- | --- |
| `POST /api/reports` | Submit a report (optional `Idempotency-Key` header) |
| `GET /api/track/{reference}` | Citizen tracking |
| `GET /api/public/options`, `POST /api/public/suggest-category` | Form lists, category suggestion |
| `POST /api/institutions/register` | An institution asks for an account |
| `POST /api/admin/institutions/{id}/decision` | The administrator accepts or refuses it |
| `GET /api/admin/dashboard` | Statistics, administrator only |
| `POST /api/auth/login`, `/logout`; `GET, PUT /api/account` | Session and own account |
| `GET /api/incidents`, `GET, PUT /api/incidents/{id}` | Shared board with filters and pages; details; correct details |
| `GET /api/incidents/overview` | Situation by area; who works on what (names only for coordinator and admin) |
| `PUT /api/account/interests` | Institution chooses the problems it follows |
| `POST /api/incidents/{id}/claim`, `/start`, `/resolve`, `/release` | Institution actions |
| `POST /api/incidents/{id}/status`, `/release/decision` | Coordinator actions |
| `GET /api/incidents/{id}/contacts` | Name and phone; every view is logged |
| `GET, DELETE /api/reports/{id}`; `POST .../correction`, `/move`, `/reject` | Review single reports |
| `GET /api/notifications`, `POST /api/notifications/read` | Staff notifications |
| `/api/admin/users`, `/institutions`, `/camps`, `/categories`, `/audit` | Administration |
| `GET /api/health`, `/api/ready` | Process is alive; database is reachable |

## Security and privacy

- Passwords: PBKDF2-SHA256 with 600,000 rounds. Tokens: signed, valid 8 hours, cancelled on logout or password change.
- Name, ID and phone are encrypted (Fernet). The ID is never shown to anyone. A keyed HMAC counts distinct citizens without revealing them.
- A citizen sees only the title and status of the report whose random reference they hold: no other report, no name, not even the institution. Institutions learn only that a problem is taken, not by whom; this also covers notes, filters, notifications and error messages.
- One weak point remains: the incident title is text typed by a citizen, and institutions see it. The form asks for no names, and long numbers are removed, but a name typed in the title would be visible to institutions.
- Identity never reaches the risk model, the public pages, the browser's storage or the logs.
- Text from users is always inserted as text, and the Content-Security-Policy blocks outside scripts. Database queries are parameterized.
- Rate limits per address, plus a login limit per account. Requests are limited to 16 KB.
- Production refuses to start with missing, short, repeated or development secrets, or without TLS to the database.
