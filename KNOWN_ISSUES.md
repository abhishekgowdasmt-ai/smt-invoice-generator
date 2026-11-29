# Known Issues

Updated: 2026-11-29

| ID | Status | Issue | Next step |
|---|---|---|---|
| DOC-01 | Updated locally | Handoff previously named a stale Git tip and exposed a local test driver's credentials | Current tip and continuation state are recorded; do not add test credentials back |
| DB-018 | Present on disposable test DB; other DBs unverified | Selected 018 function effect was observed on `smt_revision8_test`; `smt_dev` and production were not queried | Recheck only under separate authorization; do not reapply to the verified test DB |
| DB-019 | Present on disposable test DB; other DBs unverified | OTP table and owner policy were observed on test DB; local OTP file fallback remains in code | Verify other DBs only if authorized; keep local OTP exposure off outside dev |
| DB-020 | Present on disposable test DB; other DBs unverified | Package fields and maintenance table/RLS were observed on test DB | Run ETS end-to-end tests with a reviewed disposable fixture |
| DB-021/022 | Blocked | Both local migrations are approved. PostgreSQL rejected the supplied operator login before backup. | Privately configure the local postgres libpq credential, then run the backup/restore/apply tool on smt_revision8_test. |
| TEST-01 | Resolved for the populated suites | The existing disposable test configuration resolves its application owner. All 23 selected workflow tests passed. | Use that fixture for the remaining integration tests. |
| TEST-02 | Tested and passed | All 16 Flutter tests passed and Dart analysis was clean | Physical device and full integration testing still open |
| RAC-01 | Implemented locally; DB acceptance pending | Km payout now uses GPS only; missing/low-quality trail blocks rate quote and requires a reason for manual amount | Verify against disposable trip sessions and real device traces before operational use |
| RAC-02 | Implemented locally; database/device acceptance pending | Foreground GPS durable outbox preserves event IDs; all four outbox tests passed; server idempotency depends on migration 021 | Apply approved 021 after verified backup, then run disposable-DB retry test and device acceptance |
| RAC-03 | Implemented locally; integration acceptance pending | Accuracy, long gaps, non-increasing timestamps, and implausible speed lower GPS quality | Review thresholds against representative traces; no odometer substitution |
| RAC-04 | Implemented and tested locally | Round trips require review of available GPS evidence and a reasoned manual amount. Older records without a round-trip label can be marked during payout entry. | Verify the workflow on a populated disposable database. Automatic return validation awaits verified stop coordinates. |
| CORE-01 | Tested and passed locally | Concurrent identical client requests returned the same booking in the disposable cross-app suite. | Retain the concurrency regression. |
| OTP-01 | Partially verified | Three populated OTP tests passed with mocked delivery, covering login, reuse rejection, reset and unknown phone. | Concurrent issuance and real provider acceptance remain separate checks. |
| ETS-01 | Implemented, partially verified | Staff-role reads and monthly forms passed focused checks. Full accounting writes and concurrent allocation need 022 and populated fixtures | Apply approved 022 after verified backup and verify contract/company totals on disposable data |
| WEB-01 | Tested and passed locally | Browser submitted an outstation request, recorded a staff quote and verified history after reload. HTTP tests cover staff access. | Notifications were mocked. |
| MAIL-01 | Tested and passed | Two focused inquiry-email rendering tests passed | Delivery was mocked during HTTP acceptance |
| SEC-01 | Partial | Main Flask/RAC path requires separate staff/dispatch secrets; the unused RAC seed no longer creates its built-in admin. Driver token can still fall back to `STAFF_TOKEN` for local compatibility | Review host secret readiness only with authorized host access; consider a separate `DRIVER_TOKEN` requirement before a release |
| BUILD-01 | In progress | Debug APK built and both login screens opened on a Pixel 7 emulator. | Complete authenticated trip/GPS flows, physical handset testing and release signing. |
| INT-01 | Unverified | Production WhatsApp/Zoho/email delivery state is not confirmed | Keep delivery mocked; real messages and provider changes require separate approval |

The owner authorized publishing this checkpoint to GitHub `main`. Production database changes, deployment and external messages remain separately controlled.
