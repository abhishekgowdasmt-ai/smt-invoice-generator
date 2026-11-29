# Testing Register

Updated: 2026-11-29

## Historical evidence in repository reports

| Check | Recorded result | Source / limitation |
|---|---|---|
| Prompt 9 backend suites | 76 passed, 1 skipped in extra verification | `DEVELOPMENT_COMPLETION_AUDIT.md`; historical run |
| Prompt 10 backend suites | 80 ran, 0 failures, 1 skipped | `FINAL_ACCEPTANCE_REPORT.md`; historical run |
| Prompt 10 acceptance harness | 32 pass, 1 fail (client cancel) | Client cancellation depended on migration 018 |
| Flutter Prompt 10 | Analyze passed; 4/4 tests; debug APK built | Physical device/emulator install was recorded as not tested |
| Master Prompt 11 Phases 2–8 | Flutter tests passed; analysis had info-only lints; backend compile passed | Release APK rebuild blocked by Gradle download timeout |

## Current continuation

| Check | Result | Notes |
|---|---|---|
| Disposable PostgreSQL read checks | Passed | Loopback smt_revision8_test with enforced read-only transactions. Owner and staff roles executed dashboard, contracts, maintenance, monthly account/utilization and SLA queries, with and without a branch. Synthetic actor had no assigned rows. |
| GPS/payout tests | Passed: 19 | Includes coverage at trip boundaries, assigned-driver consistency, staff exceptions and precise SLA classification. |
| Outstation quote helper tests | Passed: 3 | `unittest`; append-only history, validation, service type; no customer message |
| Client retry lock-key tests | Passed: 1 | `unittest`; stable signed key and company/request scope |
| ETS numeric and contribution tests | Passed: 3 | `unittest`; rejects NaN and infinities and checks package less driver-pay contribution |
| Inquiry email rendering tests | Passed: 2 | Renders safe output only; does not call email/Zoho |
| Focused Python tests | Passed: 38 | GPS/payout 19, monthly ETS 10, ETS numeric 3, outstation helpers 3, inquiry email 2, client lock key 1. Includes mocked database writer calls. |
| Python compilation | Passed | All changed backend modules compiled with the configured Python runtime |
| JavaScript syntax | Passed | `node --check` for modified public/admin scripts; ETS nine-column renderer included |
| `git diff --check` | Passed | Whitespace check passed after the latest code edits |
| Isolated Flask regression suite | Passed: 10 | Temporary SQLite and RAC stores, synthetic staff cookie, startup and access checks, public inquiry followed by two staff quotes, notification threads mocked for the inquiry. |
| Populated PostgreSQL suites | Passed: 23, no skips | Cross-app workflows 9, client portal 4, driver OTP 3, mobile staff authentication 4, client trip visibility 3. Used the verified disposable owner fixture, synthetic records, isolated web stores and mocked OTP delivery. Covered concurrent booking retry, assignment through completion, billable visibility and access isolation. |
| Migration-dependent writes and finance reconciliation | Pending | GPS event-ID retry, ETS monthly posting and concurrent cost splits, and final trip-to-paid-payout reconciliation require further acceptance. |
| Flutter suite | Passed: 16/16 | `flutter test --no-pub`, including four GPS outbox tests and tests for stale responses, offline session recovery and rejected stored tokens. |
| Android emulator | Passed for navigation | Built and installed the debug APK on a Pixel 7 emulator. Opened both sign-in screens and returned to the role selector. The supervisor screen reported an unreachable QA server. Authenticated trip/GPS flows are pending. |
| Outstation browser workflow | Passed | Chrome submitted the public form to isolated Flask, recorded a staff quote and verified persisted history on reload. Notifications were mocked. |
| Dart analyzer | Passed; no issues found | Full `driver_app` analysis after fixing supervisor context guards and nullable map entries |
| ETS browser forms | Passed in headless Chrome | Actual markup and JS with synthetic API responses. Checked partial-month entry, explicit cost allocation and disabled writes when 022 is absent. |
| Round-trip payout review | Tested and passed in Chrome with a synthetic API and in service unit tests | Creation and review of an existing payout require a manual amount, staff confirmation and a reason. The server rejected both rate modes and prevented an unreviewed legacy payout from being marked paid. Populated database writes remain pending. |
| Physical Android device acceptance | Not tested | No new device evidence. |
| Real WhatsApp/email/Zoho delivery | Not tested | No real external messages were sent |

`pytest` is not installed in the configured Python runtime. Repository tests use `unittest`; no package was installed.

## Required final coverage

- Auth, authorization, RLS, transactions, concurrency, client cancellation, OTP, finance, ETS, notifications, reports, and cross-company/branch isolation.
- RAC import/OCR/mapping, assignment, mocked WhatsApp content, trip lifecycle, GPS buffer recovery and quality, payout calculation, and SLA.
- ETS contracts, vehicle/driver links, maintenance, expiry, utilization, cost, and profitability reconciliation.
- Web/client portal request, quote, finance, and support flows.
- Flutter driver/supervisor role isolation, GPS persistence/retry, session handling, and device acceptance.
- End-to-end supervisor assignment → driver completion → finance/payout flow.

Do not mark a skipped suite as passed. Do not use live customer data or production. Do not send real notifications during tests.
