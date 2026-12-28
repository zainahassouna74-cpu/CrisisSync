# Course checklist and repaired problems

**Ready** means built and tested in the repository. **You do** means it needs your cloud account.

| Requirement | State | Where |
| --- | --- | --- |
| Web interface that works on a phone | Ready | `web/`, `tests/test_browser.py` |
| REST API with POST, GET, PUT, DELETE | Ready | `docs/architecture.md` |
| Compute in the cloud | You do | Deployment steps 1 to 3 |
| Cloud database with 50+ synthetic records | You do: the command loads 452 | Deployment step 2 |
| HTTPS | You do: Render provides it; check the public link | Deployment step 3 |
| Only authorized users change data | Ready | `tests/test_access.py` |
| One cloud feature: automatic backup | Ready in code; you add two secrets and run it once | Deployment step 4 |
| Budget alert and usage screenshot | You do | Deployment step 5 |
| Cost for 100 and 10,000 users | Ready; check prices again | Deployment step 6 |
| Provider: AWS, Azure or Google Cloud | Render, by instructor approval; keep it in writing | |
| Public link, GitHub, README | README ready; you publish | |
| Demo video, 3 to 5 minutes | Script ready | `docs/demo-script.md` |
| Report, about 15 pages | The old draft describes the old system and must be updated | |

The course asks you to cite every source, including code. Mention AI assistance in the report if the instructor expects it.

## Main problems repaired

| Problem in the previous version | Now |
| --- | --- |
| Three scores: 0 to 5, 0 to 100, and a manual priority | One score from 0 to 10 in one file |
| Sending a camp code let a citizen choose severity and danger | That path is removed; extra fields are refused |
| Two separate assignment systems, so a team and an organization could own one incident | One claim table for everybody |
| Resolving updated one report and left the linked ones behind | Only the incident has a status |
| Releasing a claim left the report "In Progress", so nobody could claim it again | Release returns the incident to Open |
| Wrong merges: a text threshold of 0.01 accepted almost anything | Threshold measured and raised; uncertain matches are suggestions |
| New reports could join resolved incidents | They open a new incident with a suggestion |
| A claim could fail with error 500, because the database error came before the protected step | Row lock, then a clear 409 |
| A coordinator of one camp could approve a release in another | Camp is checked first |
| Some roles caused error 500 in organization pages | Role check returns 403 everywhere |
| A retry key ignored who the reporter was | The keyed fingerprint includes identity |
| No municipality or administrator role, no dashboard, and no way for an institution to register | Added |
| The health check failed when the database was down | `health` and `ready` are separate |
| Docker image excluded documentation-folder data; setup steps did not match the seed script | The image lists exactly what it needs; the README commands were run |
| Old web framework version with known security problems | Updated and audited |
| A missing button stopped the whole live page (25 December audit) | A test compares the page with its scripts |
