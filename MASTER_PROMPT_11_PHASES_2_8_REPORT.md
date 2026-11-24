# SMT Mobile — Phases 2–8 completion report

Built on Phase 1 combined auth. Single APK: Driver Mode + full Supervisor Mode
against existing Flask / PostgreSQL APIs. `/admin` remains operational.

## Scope delivered

| Phase | Delivered |
|-------|-----------|
| 2 | Live operations dashboard, finance snapshot, unread alerts, 5-tab supervisor shell |
| 3 | Bookings list/filters, create retail booking, assign/reassign/unassign/start/complete/cancel, history |
| 4 | Drivers / vehicles / companies directory; owner verify/activate/provision; company settlement peek |
| 5 | Finance dashboard, invoices (issue/void), payouts (mark paid), expenses list |
| 6 | Supervisor notifications + mark read; reports runner for existing report names |
| 7 | Pull-to-refresh, error cards/retry, session 401 → login gate, loading indicators, phone layouts |
| 8 | Flutter analyze/tests, release APK, local commit, this report |

## Backend additions (minimal)

- `GET /api/operations/assignable-drivers` — verified active drivers for staff/owner under RLS
- `GET /api/operations/assignable-vehicles` — active vehicles for staff/owner under RLS

Owner-only directory APIs (`/api/drivers`, `/api/vehicles`, `/api/companies`) unchanged.
Assignable lists unblock staff assignment without weakening owner gates.

## Security

- Supervisor APIs still require staff Bearer + `accepted_staff` + Postgres role checks
- Driver and staff tokens remain differently salted
- Owner-only actions stay owner-gated on the backend
- UI never invents booking/finance status changes

## OTP / production blockers (unchanged)

- WhatsApp bridge required for real OTP delivery
- Migration 019 required for OTP table
- No SMS provider configured
- `SMT_OTP_DEV_EXPOSE` / `SMT_MOBILE_LOCAL_LOGIN` are local-only flags

## Verification

- `flutter test` — All tests passed (including supervisor shell navigation)
- `flutter analyze` — info-only lints (no errors/warnings after unused-var fix)
- backend `compileall` on `app.py` / `operations_duty.py` — OK
- Release APK rebuild blocked in this session by Gradle wrapper network timeout
  (`Connection timed out` downloading `gradle-9.5.0-all.zip`). Re-run
  `flutter build apk --release --dart-define=API_BASE_URL=http://<lan-ip>:5000`
  when services.gradle.org is reachable; previous debug APK at
  `C:\Users\user\Downloads\SMT-Mobile-debug.apk` is Phase 1 only.

## Preserve

- Driver Mode features
- `/admin` website
- Client portal
- RAC JSON / SQLite / Zoho / production config


Local commit: bdcc3b45eed86dd1677f3e7a6b45fbd6b4e13398
