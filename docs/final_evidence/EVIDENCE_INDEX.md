# Evidence Index — Phase 9 Closeout

No screenshot is marked captured unless an actual image file is present beside this index. The final audit did not save screenshots; the entries below are pending manual capture. Use synthetic data only, hide browser address tokens and account identifiers, and label local versus deployed environment. Do not capture PII, credentials, connection strings, encryption keys, full tracking tokens, or real citizen data.

For a manual capture, open the named screen with a synthetic record, confirm the visible environment label, redact identifiers, capture the full browser window, then save under `docs/final_evidence/` using the filename below. For service dashboards, the project owner must sign in; capture only aggregate monitoring and redact project/account IDs where needed.

| File | Requirement evidenced | Environment | Status / manual action |
|---|---|---|---|
| 01_Home.png | Home and navigation | Local / deployed separately | Not captured; open home and capture nav |
| 02_Citizen_Form.png | Citizen form | Local | Not captured; synthetic blank form |
| 03_Report_Categories.png | Categories and icons | Local | Not captured; show category grid |
| 04_Report_Submission.png | Submit flow | Local synthetic | Not captured; submit synthetic report |
| 05_Automatic_Reference.png | Generated reference | Local synthetic | Not captured; redact tracking token |
| 06_Tracking_Submitted.png | Tracking page | Local synthetic | Not captured; redact token |
| 07_Coordinator_Login.png | Coordinator login | Local synthetic | Not captured; hide credentials |
| 08_Coordinator_Dashboard.png | Coordinator dashboard | Local synthetic | Not captured; synthetic data only |
| 09_Report_Verified.png | Report review | Local synthetic | Not captured; open report review |
| 10_Team_Assignment.png | Team assignment | Local synthetic | Not captured; show assignment |
| 11_Response_Team_Dashboard.png | Team dashboard | Local synthetic | Not captured; show team queue |
| 12_In_Progress.png | In-progress lifecycle | Local synthetic | Not captured; show status |
| 13_Resolved.png | Resolved lifecycle | Local synthetic | Not captured; show status |
| 14_Closed.png | Closed lifecycle | Local synthetic | Not captured; show status |
| 15_Final_Tracking.png | Final tracking status | Local synthetic | Not captured; hide token |
| 16_Organization_Dashboard.png | Organization dashboard | Local synthetic | Not captured; synthetic account only |
| 17_NLP_Clustering.png | Cluster results | Local synthetic | Not captured; use example set |
| 18_Risk_Scoring.png | Risk score | Local synthetic | Not captured; synthetic cluster |
| 19_Risk_Explanation.png | Explainability | Local synthetic | Not captured; show factors |
| 20_Organization_Claim.png | Claim incident | Local synthetic | Not captured; synthetic org |
| 21_Claim_Visibility.png | Claim visibility | Local synthetic | Not captured; show authorized view |
| 22_Duplicate_Claim_Prevention.png | Atomic duplicate prevention | Local synthetic | Not captured; show conflict result |
| 23_Notifications.png | Notifications | Local synthetic | Not captured; synthetic event |
| 24_Access_Denied.png | RBAC denial | Local synthetic | Not captured; show denied response |
| 25_Synthetic_Data_Count.png | 150 synthetic reports | Local DB | Not captured; show aggregate count only |
| 26_GET_Operation.png | GET API | Local synthetic | Not captured; hide headers/tokens |
| 27_POST_Operation.png | POST API | Local synthetic | Not captured; redact response secret |
| 28_PUT_Operation.png | PUT API | Local synthetic | Not captured; synthetic record only |
| 29_DELETE_Operation.png | Safe test-only DELETE | Local isolated | Not captured; use disposable test DB only |
| 30_Backup.png | Backup | Local isolated | Not captured; hide path/secret material |
| 31_Restore_Test.png | Restore | Local isolated | Not captured; isolated DB only |
| 32_Render_Monitoring.png | Render monitoring | Deployed | Owner sign-in required; capture aggregate metrics |
| 33_Neon_Monitoring.png | Neon monitoring/schema | Deployed | Owner sign-in required; redact identifiers |
| 34_Budget_Alert.png | Budget alert | Cloud account | Owner sign-in required; capture config/status |
| 35_Health_Check.png | Health endpoint | Deployed | Not captured; request `/api/health` |
| 36_Readiness_Check.png | Readiness endpoint | Deployed | Not captured; request `/api/ready` |
| 37_Docker_Test.png | Docker test | Local isolated | Not captured; show successful container result |
| 38_PostgreSQL_Migration.png | PostgreSQL migration | Isolated PG | Not captured; current revision output |
| 39_Automated_Tests.png | Automated tests | Local | Not captured; terminal summary only |
| 40_NLP_Evaluation.png | NLP evaluation | Local | Not captured; show evaluation JSON summary |
| 41_Mobile_View.png | Mobile layout | Local | Not captured; responsive viewport |
| 42_Offline_Mode.png | Offline mode | Local | Not captured; browser offline state |
| 43_Render_Deployment.png | Phase 9 deployment | Deployed | Not captured; only after approved deployment |
