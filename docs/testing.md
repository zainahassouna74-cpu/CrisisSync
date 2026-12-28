# Test and evaluation results

Measured on 26 December 2026 in a Linux workspace, PostgreSQL 16. Reproduce with the commands in the README.

## Automated tests

| Run | Result |
| --- | --- |
| Python 3.13, everything including real Chromium | **192 passed** |
| Python 3.12 and 3.14, everything except the browser | **166 passed** on each |
| `pip-audit` on `requirements.txt` | No known vulnerabilities |

| File | What it proves |
| --- | --- |
| `test_workflow.py` | The complete demo scenario; claiming before verification; chosen problems; area overview; release; reopening |
| `test_access.py` | 19 endpoints x every role: allowed, or exactly 401/403; other camp and other institution |
| `test_intake.py` | Required fields, refused priority fields, retries, encryption, no privacy leaks, limits |
| `test_risk.py` | Formula, score boundaries, negation, uncertain danger, human correction |
| `test_clustering.py` | Same problem in other words; different place, camp, time or problem |
| `test_concurrency.py` | 9 claims at once: one winner; 15 reports at once: one incident; retries at once: one report |
| `test_system.py` | Fresh install, upgrade of old data, demo seed, unsafe settings, database failure |
| `test_privacy.py` | Attacks: reading other people's reports, guessing references, forging tokens, opening every staff address without login, finding the owner's name indirectly, registering with extra power |
| `test_browser.py` | Phone form, 4 pages at 4 screen widths, offline draft, staff and admin screens |

Also checked by hand:

- **Docker Compose** from an empty database: migration, start, seed, health, non-root user, database stopped and started again (503, then 200). Docker Hub was blocked in the workspace, so the `python` and `postgres` base images were local Ubuntu 24.04 stand-ins with Python 3.12 and PostgreSQL 16. The GitHub workflow builds with the real images.
- **Old database**: 150 reports created by the original code and seed were upgraded; all reports, 497 history rows and logins were kept.
- **Backup**: the dump and restore commands were run locally on the first demo data set and returned every report.

**Not checked:** the live Render and Neon services, HTTPS on the public address, the GitHub workflows on GitHub, budget alerts, real phones, and screen readers.

**The test that "hangs".** The old HTTP intake test finished in under one second here, on Python 3.13 and 3.14, so the hang could not be reproduced and its cause is not proven. The two stacked middlewares that replayed request bodies were replaced by one, tests now talk to a real server, and every test stops after 60 seconds.

## Risk model

565 synthetic reports from 155 hand-written scenarios, 17 categories, 200 incidents. Labels follow the priority policy in `needs-study.md`. Labels come from the scenario definition in `ml/scenarios.txt`, never from a model. Fields: `report_id`, `synthetic_citizen_id`, `synthetic_name`, `synthetic_phone`, `governorate`, `camp_id`, `neighborhood`, `landmark`, `incident_title`, `incident_description`, `category`, `risk_label` (Low, Medium, High), `immediate_danger` (0 or 1), `report_datetime`, `ground_truth_incident_group`, `scenario_id`.

5-fold cross-validation **grouped by scenario**: reworded copies of one story are never in both training and test data.

| Method | Accuracy | Precision | Recall | Macro F1 | High-risk recall |
| --- | --- | --- | --- | --- | --- |
| Old keyword rules | 0.320 | 0.386 | 0.372 | 0.221 | 0.124 |
| Linear SVM | 0.669 | 0.644 | 0.646 | 0.642 | 0.789 |
| Logistic Regression | 0.660 | 0.642 | 0.641 | 0.640 | 0.752 |
| **Logistic Regression + safety and policy rules (used)** | **0.726** | **0.707** | **0.697** | **0.692** | **0.927** |

Precision and recall are macro averages. High-risk precision of the used method is 0.729 (F1 0.816): it prefers a false alarm to a missed danger.

| True level | Predicted Low | Predicted Medium | Predicted High |
| --- | --- | --- | --- |
| Low | 144 | 33 | 15 |
| Medium | 31 | 64 | 60 |
| High | 5 | 11 | 202 |

The two models are practically equal. Logistic Regression was chosen because it gives a confidence value. The automatic category is right 61% of the time; the citizen can choose instead.

**Second check** on the 150 demo texts, which were not used for training: accuracy 0.840, macro F1 0.810, high-risk recall 0.958 (old rules: accuracy 0.380, macro F1 0.242). All 6 dangerous texts were found, with 1 false alarm. 16 of the 24 wrong answers were flagged for human review.

### Limits

- The same author wrote the training stories, the demo stories, the word lists and the safety rules. Real reports will be harder, and these numbers are not field accuracy.
- The policy rules were also written by looking at these stories, which makes the high-risk numbers look better than they would on real reports.
- The safety rules scored 1.0 on the training data, but they were written while looking at it, so only the second check says something about them. One wording gap was fixed after seeing a demo text.
- "Medium" is the hardest level. This is why a coordinator verifies every incident.

## Grouping reports into incidents

Tested on pairs of reports, using half of the scenarios to choose the threshold and the other half for the result.

| Hard case: different problems of one category at the same place and time | Precision | Recall | Wrong merges |
| --- | --- | --- | --- |
| Old text threshold 0.01 | 0.241 | 1.000 | 1,146 |
| New text threshold 0.20 | 0.979 | 0.896 | 7 |

With the normal places and times of the dataset: precision 1.000, recall 0.896. The threshold prefers a missed merge, which a coordinator can fix, to a wrong merge, which could hide a problem.
