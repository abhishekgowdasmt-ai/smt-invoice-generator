# Development Master Plan

Status: approved to proceed with repository development; production deployment, real messaging, and migrations remain separately gated where the repository requires owner approval.

## Operating decisions

- Payable distance: GPS trail distance. Do not silently substitute odometer distance. Missing or low-quality GPS needs an explicit, auditable manual exception.
- Round trips require GPS trail review and an auditable staff-entered amount and reason while the planned stop has no verified coordinates.
- Payout SLA: starts at trip completion; 48 elapsed hours. Store timestamps consistently and display business times in `Asia/Kolkata`.
- Driver GPS: foreground tracking with durable offline buffering and safe retry. Background tracking is out of scope unless separately approved.
- Outstation initial scope: public request and manual quote only; no automatic pricing or payment collection.
- Preserve RAC JSON/SQLite, Zoho, supervisor website, and the combined Driver/Supervisor app.
- Use only a verified disposable database for tests. Never point test tooling at `smt_dev` or production.

## Phases

| Phase | Business objective | State | Main components | Database / dependency | Acceptance gate |
|---|---|---|---|---|---|
| 0. Baseline and records | Establish repository, schema, risks, and test evidence | Complete for repo and disposable DB; local `smt_dev` remains unverified | Handoff, reports, `dev-db`, registers | Initial catalog check plus restore-verified 021 and 022 on the test DB | Verified migration-object inventory; registers kept current |
| 1. Integrity and auth | Close client-cancel, OTP, retry/idempotency, and ownership gaps | In progress; 28 populated tests passed across five suites | `operations_client_portal.py`, `operations_driver_otp.py`, auth modules, SQL 018/019 | Selected 018/019 effects are present on `smt_revision8_test`; no `smt_dev` or production check | Retain the populated regression suite |
| 2. RAC reliability | Make ingestion, trip, GPS, distance, and payout behavior dependable | In progress; GPS policy implemented locally | RAC backend/frontend, `operations_duty.py`, `operations_gps.py`, `operations_finance.py`, `gps_tracker.dart` | 021 applied on the disposable database | Validate trail quality, retry behavior, payout calculations, and trip lifecycle end-to-end |
| 3. ETS completion | Complete corporate fleet costs, compliance, utilization, and profitability | In progress; contract/maintenance code exists, dashboard totals corrected | `operations_ets.py`, `/api/ets/*`, Admin ETS page | 020 prerequisites and 022 accounting objects verified on `smt_revision8_test` | Verify contract, vehicle/driver scope, maintenance, utilization, and profitability on disposable data |
| 4. Supervisor website | Complete usable branch-scoped RAC/ETS/finance operations | In progress; existing web workflows extended | `admin.html`, `admin.js`, Flask APIs | Avoid schema change unless a verified gap requires it | Walk supported workflows in browser and verify branch authorization |
| 5. Combined mobile | Preserve both modes and add network-resilient foreground GPS | In progress; 16 Flutter tests passed and debug APK launched on emulator | `driver_app/lib/**`, Flutter services/controllers | Event-ID upload and replay verified on the disposable database | Run Flutter test/analyze and verify foreground lifecycle, retry and mode isolation |
| 6. Finance and reports | Align settlement and profitability across RAC/ETS | In progress; GPS payout basis and completion SLA implemented locally | `operations_finance.py`, `operations_reports.py`, web/mobile finance | GPS event replay, paid payout and 48-hour SLA verified on PostgreSQL | Reconcile payouts, SLA, manual exceptions, reports, and ETS cost inputs |
| 7. Notifications and integrations | Make alerts reliable without unintended external sends | Existing in-app paths retained; new work not fully validated | WhatsApp bridge, notification APIs, client/driver UI | Reuse 016/017; no new integration migration | Validate with mocks only; owner approval required for real messages |
| 8. Security and maintainability | Review RLS, auth, validation, rate limits, observability, recovery | In progress; source cleanup and inquiry escaping reviewed | auth modules, `dev_postgres.py`, SQL, API clients | No new security migration proposed | Complete code regression and local access review; host secrets remain unverified |
| 9. Outstation request/quote | Add public request intake and manual quote without payments | Tested and passed locally in Chrome and Flask | Public website/inquiry API and supervisor inquiry workflow | Reuses existing SQLite inquiry row; no schema change | Public form, staff quote and persisted history verified in Chrome with mocked delivery |
| 10. Full acceptance and release readiness | Verify agreed scope and prepare release package | Pending | Backend, browser, Flutter, deployment docs | Disposable DB only; production separate | Full test register, device acceptance, rollback/backup plan, owner release gate |

## Current blockers and gates

- The dedicated disposable test configuration resolves its application owner on `smt_revision8_test`. Five populated suites passed 28 tests. The development bootstrap identity previously used for preflight was a different identity.
- Seed script `dev-db/004_staff_identity_seed.sql` includes a DELETE and identity status changes; do not apply it wholesale to an existing test DB without reviewing the affected rows. Prefer a minimal, isolated fixture if approved.
- The historic `smt_dev` assertions in the handoff have not been rechecked. No production connection has been made.
- All 16 Flutter tests passed. Dart analysis was clean. The debug APK opened each role's sign-in screen on a Pixel 7 emulator. A separate instrumented Pixel 7 run authenticated both roles, recovered two buffered samples after a transport outage and reconciled payment. The Motorola handset captured real GPS and replayed a buffered event exactly once. Moving-route distance and actual network-loss checks remain open.
- A direct `pytest` run is unavailable because the configured Python does not contain `pytest`; focused repository tests use `unittest` and those pure suites pass.
- The requested project Python runtime is available at `%LOCALAPPDATA%\\smt-python\\python.exe`; use it instead of installing another Python.
- The owner approved publishing this checkpoint to GitHub `main`. Deployment, production migrations and external messages require separate approval.

Monthly ETS accounting follows the owner's decisions. Shared receipts remain separate until staff allocate INR amounts. Partial months display agreed terms and require staff-entered amounts. Migration 022 adds auditable entries and allocation storage. The owner approved 021 and 022 on local `smt_revision8_test` after a restore-verified backup. Both migrations were applied and verified. Populated writes reconciled contract and company totals and the GPS-based payout through payment.
