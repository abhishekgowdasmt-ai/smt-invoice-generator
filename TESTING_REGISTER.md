# Testing Register

Updated: 2026-12-02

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
| Populated PostgreSQL suites | 28 passed across two runs, no skips | Cross-app workflows 14, client portal 4, driver OTP 3, mobile staff authentication 4, client trip visibility 3. Used the verified disposable owner fixture, synthetic records, isolated web stores and mocked OTP delivery. Covered client cancellation, concurrent booking retry, assignment through completion, billable visibility and access isolation. |
| Migration-dependent writes and finance reconciliation | Passed on PostgreSQL | Replayed an event after reconnect, matched the quote to GPS distance and checked the paid ledger and 48-hour deadline. Verified partial-month terms, competing receipt allocations, company totals and staff branch isolation. |
| Flutter suite | Passed: 16/16 | `flutter test --no-pub`, including four GPS outbox tests and tests for stale responses, offline session recovery and rejected stored tokens. |
| Android emulator | Passed for login navigation and authenticated mobile services | A temporary instrumented debug build on Pixel 7 used the actual Flutter auth, driver, supervisor and file-backed outbox code with isolated Flask. The supervisor assigned a trip and the driver started it. Removing the emulator’s local API connection retained two synthetic GPS samples. Reconnection restored the driver session, replayed a sample after a simulated lost acknowledgement, left exactly two points on the server and reconciled the GPS amount through paid company settlement. |
| Outstation browser workflow | Passed | Chrome submitted the public form to isolated Flask, recorded a staff quote and verified persisted history on reload. Notifications were mocked. |
| Dart analyzer | Passed; no issues found | Full `driver_app` analysis after fixing supervisor context guards and nullable map entries |
| ETS browser forms | Passed in headless Chrome | Actual markup and JS with synthetic API responses. Checked partial-month entry, explicit cost allocation and disabled writes when 022 is absent. |
| Round-trip payout review | Passed in Chrome, service tests and on local PostgreSQL | The populated workflow rejected an automatic quote and unconfirmed manual payout, then accepted a reviewed amount and recorded payment. |
| Physical Android driver workflow | Passed on Motorola edge 60 pro, Android 16, on 2 December 2026 | Installed the delivered SMT Mobile 1.0.0 debug APK. The driver signed in, received and accepted a test duty, granted foreground location access, started the trip and completed it on the phone. The local database recorded three real GPS samples. While the test API returned HTTP 503 for GPS uploads, one event stayed on the phone. After recovery its UUID appeared exactly once in PostgreSQL and the queue emptied. A ₹1 test payout reconciled with company settlement and the 48-hour deadline. The phone displayed the paid entry after tapping Retry. |
| Physical field-test limits | Open | The handset was stationary. Moving-route accuracy and actual Wi-Fi or cellular loss remain open. Supervisor sign-in opened on the phone. Authenticated supervisor actions were verified previously on the emulator. |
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
