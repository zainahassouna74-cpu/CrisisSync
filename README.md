# CrisisSync

A cloud platform for reporting problems in displacement camps, ranking them by priority, and making sure only one institution responds to each problem. It is a university Cloud Computing project.

> **Academic prototype.** All data is synthetic. This is not an emergency service. The form accepts only fictional identifiers (`DEMO-ID-000001`) and fictional phone numbers (`0500000001`).

## How it works

1. A citizen describes what happened and where. No account is needed.
2. The server detects the category and risk level, and finds immediate danger such as fire or trapped people.
3. Reports about the same problem join one shared **incident**. More distinct citizens raise its priority.
4. Every institution chooses the kinds of problems it follows, and is notified about them in the whole Gaza Strip. Municipalities see only their own area.
5. One institution marks a problem with "we will work on it". The others see only that somebody is working on it, never who. The camp coordinator verifies reports in parallel, so help does not wait.
6. When it is resolved, every linked citizen sees the result with their tracking reference.

### One priority score, from 0 to 10

```text
Priority = min(10, base + 0.2 x floor(distinct reporters / 5))
base: Low 3.0 | Medium 6.0 | High 8.5 | Immediate danger 10.0
```

Flooded or damaged tents, sewage at tents or homes, hunger, contagious skin disease and children without family are always High ([why](docs/needs-study.md)).

Below 4 is Low, from 4 to below 7 is Medium, and 7 or more is High. Nobody can type a priority. A coordinator can correct a wrong prediction with a reason; the original prediction stays visible.

### Who gets in

Institutions register themselves on the website and choose the problems and areas they follow. The account stays closed until the system administrator approves it. Only the administrator sees the statistics.

## Run it on your computer

You need Docker.

```bash
docker compose up --build -d app
docker compose run --rm -e DEMO_PASSWORD='Choose-A-Password-1' app python -m backend.manage seed-demo
```

Open <http://localhost:8000>. API documentation is at <http://localhost:8000/docs>. On Windows, run the second command in PowerShell exactly as written.

All demo accounts use the password you chose:

| Account | Role |
| --- | --- |
| `coord_1` to `coord_12` | Coordinators, one per area (`coord_10` is Khan Younis Mawasi) |
| `water_org`, `shelter_org`, `health_org`, `orphan_org` | Humanitarian organizations, whole Strip |
| `north_city`, `gaza_city`, `middle_city`, `khan_city`, `rafah_city` | Municipalities, own area |
| `rapid_team` | Response team |
| `demo_admin` | System administrator |

To start again from an empty database: `docker compose down -v`.

## Tests

```bash
pip install -r requirements-dev.txt
docker compose up -d db
python -m pytest
```

Tests create and wipe their own database, whose name must contain `test`. Browser tests also need `pip install playwright` and `playwright install chromium`; without them they are skipped.

## Project map

| Path | What is inside |
| --- | --- |
| `backend/main.py` | Starts the API and the website |
| `backend/models.py`, `schemas.py`, `auth.py` | Tables, input rules, login and roles |
| `backend/routers/` | Endpoints: `public`, `register`, `reports`, `incidents`, `account`, `admin` |
| `backend/services/intake.py` | What happens when a report arrives. **Start reading here** |
| `backend/services/classifier.py`, `text.py` | Risk level, category, danger rules, Arabic text |
| `backend/services/risk.py` | The priority formula. The only place it exists |
| `backend/services/clustering.py` | Which reports describe the same problem |
| `backend/services/coordination.py` | Lifecycle, ownership, corrections |
| `backend/services/analytics.py` | Dashboard numbers |
| `backend/manage.py` | Commands: secrets, first admin, demo data, rescoring |
| `web/` | Arabic website: plain HTML, CSS and JavaScript |
| `data/`, `ml/` | Labelled dataset, training and evaluation code, trained model |
| `alembic/` | Database migrations |

## Documentation

- [Architecture, database diagram and API](docs/architecture.md)
- [Cloud deployment, backup, monitoring and cost](docs/deployment.md)
- [Study of areas, problems and priorities](docs/needs-study.md)
- [Test and model results, and their limits](docs/testing.md)
- [Course requirements checklist and repaired problems](docs/course-checklist.md)
- [Demo video script (Arabic)](docs/demo-script.md)

## Known limits

- The dataset is written by hand and is small. On stories it never saw, the model is right about seven times out of ten, so uncertain reports are flagged and a coordinator checks every incident.
- Rate limits are kept in memory. With more than one server, use a shared limit at the hosting proxy.
- The free hosting plan sleeps when idle; the first visit can take about a minute.
