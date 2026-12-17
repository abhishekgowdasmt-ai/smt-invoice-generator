# Known Issues

Updated: 2026-12-02

| ID | Status | Issue | Next step |
|---|---|---|---|
| DOC-01 | Updated locally | Handoff previously named a stale Git tip and exposed a local test driver's credentials | Current tip and continuation state are recorded; do not add test credentials back |
| DB-018 | Present on disposable test DB; other DBs unverified | Selected 018 function effect was observed on `smt_revision8_test`; `smt_dev` and production were not queried | Recheck only under separate authorization; do not reapply to the verified test DB |
| DB-019 | Present on disposable test DB; other DBs unverified | OTP table and owner policy were observed on test DB; local OTP file fallback remains in code | Verify other DBs only if authorized; keep local OTP exposure off outside dev |
| DB-020 | Present on disposable test DB; other DBs unverified | Package fields and maintenance table/RLS were observed on test DB | Run ETS end-to-end tests with a reviewed disposable fixture |
| DB-021/022 | Resolved on the disposable database | Verified a restore of all 42 public tables before applying both migrations. The application role verified the new schema and exercised real writes. | Retain the private archive and receipt. |
| TEST-01 | Resolved for the populated suites | The existing disposable test configuration resolves its application owner. All 28 selected workflow tests passed. | Retain the named disposable fixture for these regressions. |
| TEST-02 | Tested and passed | All 16 Flutter tests passed and Dart analysis was clean | Moving-route and authenticated supervisor handset checks remain open |
| RAC-01 | Verified on the disposable database | The kilometre payout matched the GPS trail. Paid and pending settlement amounts reconciled. | Verify representative handset traces. |
| RAC-02 | Verified on the disposable database | Retried driver GPS events returned the original point after sign-in. | Foreground capture and replay passed on Motorola. Check radio loss on a moving route. |
| RAC-03 | Implemented locally; integration acceptance pending | Accuracy, long gaps, non-increasing timestamps, and implausible speed lower GPS quality | Review thresholds against representative traces; no odometer substitution |
| RAC-04 | Implemented and tested locally | Round trips require review of available GPS evidence and a reasoned manual amount. Older records without a round-trip label can be marked during payout entry. | The populated workflow passed. Automatic return verification still requires verified stop coordinates. |
| CORE-01 | Tested and passed locally | Concurrent identical client requests returned the same booking in the disposable cross-app suite. | Retain the concurrency regression. |
| OTP-01 | Partially verified | Three populated OTP tests passed with mocked delivery, covering login, reuse rejection, reset and unknown phone. | Concurrent issuance and real provider acceptance remain separate checks. |
| ETS-01 | Verified on the disposable database | Partial-month terms, receipt allocation concurrency, company totals, expense ownership and staff branch restrictions passed. | Retain the accounting regressions. |
| WEB-01 | Tested and passed locally | Browser submitted an outstation request, recorded a staff quote and verified history after reload. HTTP tests cover staff access. | Notifications were mocked. |
| MAIL-01 | Tested and passed | Two focused inquiry-email rendering tests passed | Delivery was mocked during HTTP acceptance |
| SEC-01 | Partial | Main Flask/RAC path requires separate staff/dispatch secrets; the unused RAC seed no longer creates its built-in admin. Driver token can still fall back to `STAFF_TOKEN` for local compatibility | Review host secret readiness only with authorized host access; consider a separate `DRIVER_TOKEN` requirement before a release |
| BUILD-01 | Emulator service workflow passed | A temporary debug test build exercised both roles, an interrupted connection, persistent GPS retry and paid settlement on Pixel 7. | Stationary driver handset checks passed. Moving-route GPS, supervisor handset acceptance and release signing remain open. |
| MOBILE-01 | Observed on Motorola | Opening Payouts after staff recorded a payment still showed the earlier empty state. Tapping Retry displayed the paid entry. | Refresh the payout list when opening the tab and verify the change on a handset. |
| INT-01 | Unverified | Production WhatsApp/Zoho/email delivery state is not confirmed | Keep delivery mocked; real messages and provider changes require separate approval |

The owner authorized publishing this checkpoint to GitHub `main`. Production database changes, deployment and external messages remain separately controlled.
