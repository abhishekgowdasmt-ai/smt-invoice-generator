# Shree Maruthi Travels development progress

Updated 2 December 2026. This covers the Codex continuation of the existing platform. The starting revision was `b1eb46f` on local `main`.

## Implemented and verified

| Area | What changed | Evidence and limits |
|---|---|---|
| RAC trips and driver payouts | The server calculates kilometre payouts from qualified GPS trails. Staff can enter a manual amount with a reason when GPS is missing or unreliable. The 48-hour deadline starts at trip completion and displays in India Standard Time. | 19 GPS, payout and SLA tests passed. Cross-app tests exercised the trip lifecycle and billable booking visibility. An authenticated driver retried the same event ID and received the original point. The kilometre quote, pending amount and paid settlement reconciled. |
| Round trips | Finance shows the planned start, odometer readings and recorded GPS trail. Staff confirm their review and record the manual amount and reason. The server rejects automatic hourly and kilometre quotes and requires review before payment of a previously unreviewed pending round trip. | Service tests and Chrome form checks passed. Chrome used simulated finance responses. A populated round trip required staff confirmation and a reason before its manual payout was recorded and paid. |
| Corporate fleet (ETS) | The monthly report shows contract terms, company balances, vehicle use and shared costs. Partial months take staff-entered revenue and driver pay. Shared receipts stay separate until staff allocate actual amounts. The dashboard avoids multiplying contract values across joined rows. | Monthly accounting and numeric tests passed. Staff-role reads ran on PostgreSQL. Chrome exercised the forms. Populated tests posted a partial month, reconciled contract and company contributions, and exercised concurrent allocations, company restrictions and branch access. |
| Driver and supervisor mobile app | Foreground GPS samples persist locally with stable event IDs for retry. Switching accounts clears cached role data. After an offline restart the app retains the saved sign-in and offers a retry before opening either role. | All 16 Flutter tests passed, and Dart analysis was clean. The debug APK opened both sign-in screens on a Pixel 7 emulator. A separate instrumented emulator build used the mobile controllers and services for supervisor assignment, driver sign-in, offline buffering, replay and settlement. It used synthetic coordinates. The Motorola edge 60 pro passed the stationary driver workflow with real GPS, one buffered upload reconciled exactly once and a paid entry displayed after refresh. |
| Public outstation requests | The public form collects passenger count, vehicle preference and trip notes. Supervisors record manual quote revisions with amount, author and time. | Chrome submitted a request to isolated Flask, recorded a quote and verified persisted history after reload. Notification delivery was mocked. |
| Authentication and data integrity | Identical concurrent client booking requests serialize in PostgreSQL. Driver OTP requests serialize the cooldown check. Public inquiry emails escape and bound user content. The dormant RAC seed no longer creates a default admin. | Populated tests exercised booking retries, client isolation, OTP login and reset, and mobile role separation. The 10 isolated Flask regressions also passed. |

## Test results

| Run | Result |
|---|---|
| Focused Python service tests | 38 passed, including the 19 GPS/payout/SLA tests |
| Flask regression tests with isolated SQLite and RAC stores | 10 passed |
| Populated PostgreSQL suites on local `smt_revision8_test` | 28 passed with no skips across two runs. Cross-app workflows 14, client portal 4, driver OTP 3, mobile staff authentication 4, client trip visibility 3. |
| Flutter | 16 passed, clean Dart analysis, debug APK built and installed on the emulator |
| Browser | Outstation intake and quote history passed against local Flask. ETS entry forms and round-trip payout review passed using simulated API responses. |

The populated run used the established disposable application configuration referenced by `tools/prompt10_acceptance_harness.py`, synthetic records, temporary web stores and mocked OTP delivery. Tests used the application role. The local PostgreSQL operator is required for backup and schema changes. [Full test register](TESTING_REGISTER.md)

## Database status and remaining work

1. **Database migrations completed.** The local operator applied 021 and 022 after restoring the source backup and matching all 42 public table counts. [Database migration status](DATABASE_MIGRATION_STATUS.md)
2. **Application writes verified.** The local tests covered duplicate GPS uploads, paid payout reconciliation, the 48-hour completion deadline, reasoned manual payments, concurrent ETS allocations, and branch isolation.
3. **Complete the moving-route test and release signing.** Check GPS distance and actual connectivity loss on a moving route, exercise the authenticated supervisor screens on the handset and verify the owner-signed build.
4. **Review release readiness.** Legacy RAC JSON, SQLite and Zoho workflows remain in place. Production and `smt_dev` were outside this verification. No external customer or driver messages were sent. [Production readiness](PRODUCTION_READINESS.md)

The [project handoff](CODEX_HANDOFF.md) describes the architecture and application entry points. The [master plan](DEVELOPMENT_MASTER_PLAN.md) and [known issues](KNOWN_ISSUES.md) track the remaining work.
