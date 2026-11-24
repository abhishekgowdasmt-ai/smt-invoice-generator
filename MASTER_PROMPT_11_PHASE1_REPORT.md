# Master Prompt 11 — Phase 1 Final Report

Combined SMT Mobile foundation (Driver Mode + Supervisor Mode).  
Stop after Phase 1 — supervisor management modules are placeholders only.

## 1. Initial authentication audit

| Surface | Mechanism | Notes |
|---------|-----------|-------|
| Driver Flutter app | Bearer token (`driver_auth`, salt `smt-driver-v1`) | Phone+password and phone+OTP already present |
| Supervisor website `/admin` | Cookie `smt_staff` or Bearer (`staff_auth`, salt `smt-staff-v2`) | Allowlist emails; Google OAuth or loopback local login |
| Client portal | Separate client Bearer auth | Unchanged; remains web-only |
| Ops APIs | `accepted_staff()` → Postgres owner/staff identity | RLS preserved |

## 2. Driver authentication findings

- Login: `POST /api/driver/login` (password) and `POST /api/driver/otp/*` (OTP).
- Tokens issued only after backend resolves linked `users` + `drivers` rows.
- OTP codes hashed in `driver_auth_otps` (migration **019**).
- Expiry 5 minutes, attempt limit 5, resend cooldown 60 seconds, single-use consume.
- Password reset via OTP remains available.

## 3. Supervisor authentication findings

- Staff identity is allowlist-based (`STAFF_EMAILS` / defaults); no public registration.
- `staff_auth.token_from_request()` already accepted Bearer tokens (usable by Flutter).
- Web local login was HTML-only and loopback-gated.
- Google Sign-In uses browser redirect on `/admin` (not directly usable in Flutter).

## 4. Combined login implementation

- New role select screen: Driver login / Supervisor login.
- Driver login screen preserved (password, OTP, reset) with back-to-role-select.
- Supervisor login loads `/api/admin/mobile/login-options` and uses allowlisted local email when enabled.

## 5. Role-based routing

- `AppRole.driver` → existing `HomeShell` (duties, payouts, etc.).
- `AppRole.supervisor` → `SupervisorShell` (dashboard placeholder + account).
- Selecting Supervisor on the UI does not grant access; backend validates every call.

## 6. Session management

- `flutter_secure_storage` keys: `smt_driver_token`, `smt_staff_token`, `smt_session_mode`.
- Saving one mode deletes the other token.
- Logout / switch account clears storage and returns to role select.
- Expired sessions route back to the matching login gate.

## 7. OTP provider status

| Item | Status |
|------|--------|
| Approved delivery | Existing WhatsApp bridge (`WA_BRIDGE_URL`, default `http://127.0.0.1:3100`) |
| SMS provider | **Not configured** — do not invent credentials |
| Migration 019 | Required on each database that serves OTP |
| `SMT_OTP_DEV_EXPOSE` | Local-only JSON `dev_code` aid — **never production** |

**Blocker for claiming production OTP complete:** WhatsApp bridge must be running for real delivery, migration 019 must be applied, and `SMT_OTP_DEV_EXPOSE` must be off in production. No SMS vendor is selected yet.

## 8. Backend / API changes

New endpoints (reuse `staff_auth.issue_token` / allowlist / identity checks):

- `GET /api/admin/mobile/login-options`
- `POST /api/admin/mobile/local-login` — JSON staff Bearer session
- `POST /api/admin/mobile/google` — Google ID token → staff Bearer session

Guards:

- Local mobile login only when Google is unset and (loopback **or** `SMT_MOBILE_LOCAL_LOGIN=yes`).
- Google path verifies ID token audience against `GOOGLE_CLIENT_ID` and allowlist.

No driver API permission changes. `/admin` website unchanged.

## 9. Database changes

- No new Phase 1 migration.
- OTP still depends on existing **019** (`driver_auth_otps`).
- Supervisor mobile auth uses existing users/allowlist; no schema change.

## 10. Files changed (high level)

- `driver_app/lib/**` — role select, dual session, supervisor shell/login, routing, config, README, tests
- `backend/app.py` — mobile staff auth endpoints
- `tests/test_mobile_staff_auth.py` — isolation + login-options
- `MASTER_PROMPT_11_PHASE1_REPORT.md` — this report

`.env` local flags (`SMT_OTP_DEV_EXPOSE`, `SMT_MOBILE_LOCAL_LOGIN`) are gitignored and not committed.

## 11. Flutter test results

- `flutter analyze` — No issues found
- `flutter test` — All tests passed (role select, driver login/OTP UI, duty model, config)

## 12. Backend test results

- `tests.test_mobile_staff_auth` on `smt_revision8_test`:
  - login-options: PASS
  - cross-role token isolation: PASS
  - full local supervisor session: SKIPPED (owner identity not seeded on disposable DB)
- `compileall` on touched backend modules: OK
- `smt_dev` / production: not modified

## 13. Flutter analysis results

No issues found after FormField `initialValue` fix.

## 14. Android debug build results

Recorded in the commit message / follow-up after clean rebuild. Corrupted prior `app-debug.apk` EOCD was cleaned before rebuild.

## 15. Security and isolation findings

- Driver tokens (different signing salt) cannot pass `staff_auth.read_token`.
- Staff tokens cannot pass `driver_auth.read_token`.
- Mode switching clears the opposite session key.
- Unfinished supervisor modules are disabled placeholders only.
- Backend remains the authorization boundary.

## 16. Outstanding blockers

1. Apply migration **019** wherever OTP is required (`smt_revision8_test`, then `smt_dev` with approval).
2. Run WhatsApp bridge for real OTP delivery; choose an SMS provider only if WhatsApp is insufficient.
3. Seed owner/staff identity on `smt_revision8_test` to un-skip full supervisor session tests.
4. Wire Flutter Google Sign-In client SDK when `GOOGLE_CLIENT_ID` / secret are configured (backend endpoint is ready).
5. Phases 2–8 (dashboard ops, finance, reports, polish, release) not started per Master Prompt 11 stop rule.

## 17. Local Git commit hash

145cb57d34fd16e172d0f6613a8ba8dd87384982

## 18. Production / `smt_dev` confirmation

- No production changes.
- No `smt_dev` schema modifications in this phase.
- Disposable tests targeted `smt_revision8_test` only.
