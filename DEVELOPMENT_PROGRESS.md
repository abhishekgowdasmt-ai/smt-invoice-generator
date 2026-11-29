# Shree Maruthi Travels development progress

Updated 29 November 2026. This covers the Codex continuation of the existing platform. The starting revision was `b1eb46f` on local `main`.

## Implemented and verified

| Area | What changed | Evidence and limits |
|---|---|---|
| RAC trips and driver payouts | The server calculates kilometre payouts from qualified GPS trails. Staff can enter a manual amount with a reason when GPS is missing or unreliable. The 48-hour deadline starts at trip completion and displays in India Standard Time. | 19 GPS, payout and SLA tests passed. Cross-app tests exercised the trip lifecycle and billable booking visibility. GPS event-ID uploads still require migration 021. |
| Round trips | Finance shows the planned start, odometer readings and recorded GPS trail. Staff confirm their review and record the manual amount and reason. The server rejects automatic hourly and kilometre quotes and requires review before payment of a previously unreviewed pending round trip. | Service tests and Chrome form checks passed. Chrome used simulated finance responses. A populated payout write and payment reconciliation remain to be checked. |
| Corporate fleet (ETS) | The monthly report shows contract terms, company balances, vehicle use and shared costs. Partial months take staff-entered revenue and driver pay. Shared receipts stay separate until staff allocate actual amounts. The dashboard avoids multiplying contract values across joined rows. | Monthly accounting and numeric tests passed. Staff-role reads ran on PostgreSQL. Chrome exercised the forms. Migration 022 is required to persist monthly entries and allocations. |
| Driver and supervisor mobile app | Foreground GPS samples persist locally with stable event IDs for retry. Switching accounts clears cached role data. After an offline restart the app retains the saved sign-in and offers a retry before opening either role. | All 16 Flutter tests passed, and Dart analysis was clean. The debug APK opened both sign-in screens on a Pixel 7 emulator. End-to-end authenticated handset trips and physical GPS remain open. |
| Public outstation requests | The public form collects passenger count, vehicle preference and trip notes. Supervisors record manual quote revisions with amount, author and time. | Chrome submitted a request to isolated Flask, recorded a quote and verified persisted history after reload. Notification delivery was mocked. |
| Authentication and data integrity | Identical concurrent client booking requests serialize in PostgreSQL. Driver OTP requests serialize the cooldown check. Public inquiry emails escape and bound user content. The dormant RAC seed no longer creates a default admin. | Populated tests exercised booking retries, client isolation, OTP login and reset, and mobile role separation. The 10 isolated Flask regressions also passed. |

## Test results

| Run | Result |
|---|---|
| Focused Python service tests | 38 passed, including the 19 GPS/payout/SLA tests |
| Flask regression tests with isolated SQLite and RAC stores | 10 passed |
| Populated PostgreSQL suites on local `smt_revision8_test` | 23 passed with no skips. Cross-app workflows 9, client portal 4, driver OTP 3, mobile staff authentication 4, client trip visibility 3. |
| Flutter | 16 passed, clean Dart analysis, debug APK built and installed on the emulator |
| Browser | Outstation intake and quote history passed against local Flask. ETS entry forms and round-trip payout review passed using simulated API responses. |

The populated run used the established disposable application configuration referenced by `tools/prompt10_acceptance_harness.py`, synthetic records, temporary web stores and mocked OTP delivery. Tests used the application role. The local PostgreSQL operator is required for backup and schema changes. [Full test register](TESTING_REGISTER.md)

## Database status and remaining work

1. **Restore-verify a backup and apply 021 and 022 on the disposable database.** Read-only catalog checks found selected effects of 018–020. The 021 column and index and both 022 tables were absent at preflight. PostgreSQL rejected the subsequent operator login before backup. Neither migration ran. [Database migration status](DATABASE_MIGRATION_STATUS.md)
2. **Verify writes and reconciliation.** Exercise duplicate GPS uploads after reconnect, concurrent allocation of one ETS receipt, partial-month revenue and pay, branch isolation, and driver payout through payment and SLA reporting.
3. **Complete device acceptance.** Run an authenticated supervisor-to-driver trip, interrupt connectivity, resume GPS sync and verify settlement. Physical Android acceptance and release signing remain outstanding.
4. **Review release readiness.** Legacy RAC JSON, SQLite and Zoho workflows remain in place. Production and `smt_dev` were outside this verification. No external customer or driver messages were sent. [Production readiness](PRODUCTION_READINESS.md)

The [project handoff](CODEX_HANDOFF.md) describes the architecture and application entry points. The [master plan](DEVELOPMENT_MASTER_PLAN.md) and [known issues](KNOWN_ISSUES.md) track the remaining work.
