# Shree Maruthi Travels (SMT) — Complete Project Handoff for Codex

**Purpose:** Single source of truth for continuing development in Codex.  
**Owner / engineer context:** Abhishek (Software Engineer), Shree Maruthi Travels.  
**Document date:** 2026-11-25  
**App version marker:** `VERSION` → `1.0.0`  
**Primary working tree:** `smt-invoice-generator-main/`  
**Backend git tip (local):** `d666068` — SMT Mobile Phases 2–8 recorded; earlier OTP + Phase 1 commits present.

---

## 1. Project goal

Build and operate a **unified travel-operations platform** for Shree Maruthi Travels (Bangalore / Hyderabad branches) that:

1. Lets **supervisors / owners** manage bookings, driver assignment, trip lifecycle, finance, masters, and reports.
2. Lets **drivers** receive duties, run trips (accept → start → complete with km), see payouts and notifications.
3. Lets **corporate clients** request bookings, track trips, view invoices/payments, and manage their company account.
4. Keeps **legacy RAC dispatch, SQLite website admin, Zoho, and invoice-print tools** working without forcing a big-bang rewrite.
5. Uses **one Flask backend + one PostgreSQL register** for the new shared workflows, with **RLS** so owner / staff / driver / client cannot cross identity boundaries.

**Non-goals (current scope):**
- Replacing production RAC JSON / SQLite / Zoho with PostgreSQL without a separate approved cutover.
- Online client payment gateways.
- Push notifications / WebSockets / background schedulers.
- SMS OTP provider (WhatsApp bridge is the approved OTP channel).
- A separate Client Flutter app (Client stays **web-only**).

---

## 2. Product surfaces (what exists)

| Surface | Who | Tech | Entry |
|---------|-----|------|-------|
| Public marketing / enquiry site | Public | Flask + static HTML/JS | `/` |
| Supervisor Website | Owner / staff | Flask + `admin.js` | `/admin` |
| Client Web Portal | Corporate clients | Static SPA under Flask | `/client/` |
| SMT Mobile (Android APK) | Drivers **and** supervisors | Flutter (`driver_app`) | One APK, two modes |
| Invoice print tool | Staff | Static under `/admin/invoices/` | Separate from PG finance ledger |
| RAC Dispatch | Staff | RAC frontend + JSON API | `/admin/dispatch/` |
| OD Workspace | Restricted staff | Separate tool | `/admin/workspace` |
| Invoice generator (standalone folder) | Staff tooling | `invoice-generator/` | Historical / print layouts |

**Architecture decision (locked):**  
**One Flutter APK** = Driver Mode + Supervisor Mode.  
**Client remains website-only** at `/client/`.  
Supervisor Website `/admin` remains fully available alongside mobile supervisor mode.

```
┌──────────────────────┐     cookie / Bearer      ┌─────────────────────────────┐
│ Supervisor Website   │ ───────────────────────► │ Flask backend (app.py)       │
│ /admin               │                          │  /api/operations/*            │
└──────────────────────┘                          │  /api/finance/*               │
                                                  │  /api/reports/*               │
┌──────────────────────┐     Bearer (driver)      │  /api/driver/*                │
│ SMT Mobile APK       │ ───────────────────────► │  /api/client/*                │
│ Driver + Supervisor  │     Bearer (staff)       │  /api/admin/mobile/*          │
└──────────────────────┘                          │  legacy /api/v1 RAC, SQLite…  │
                                                  └──────────────┬────────────────┘
┌──────────────────────┐     cookie smt_client                     │
│ Client Portal /client│ ─────────────────────────────────────────┘
└──────────────────────┘                          ▼
                                     PostgreSQL (smt_dev / smt_revision8_test)
                                     RLS roles: smt_owner | smt_staff |
                                                smt_driver | smt_client | smt_definer
                                     App connects as smt_app → app_begin → SET LOCAL ROLE
```

---

## 3. Repository layout

```
smt-invoice-generator-main/
├── CODEX_HANDOFF.md                 ← this file
├── VERSION
├── Dockerfile / render.yaml
├── client_portal/                   ← Client SPA (index.html, app.js, styles.css)
├── driver_app/                      ← Flutter SMT Mobile (Driver + Supervisor)
├── invoice-generator/               ← Print/layout helper UI
├── dev-db/                          ← Ordered SQL migrations 001–020 + APPLY notes
├── shree-maruthi-travels-main/
│   └── shree-maruthi-travels-main/  ← Main Flask app + frontend + RAC + tools
│       ├── backend/                 ← app.py, operations_*.py, *_auth.py, .env (gitignored)
│       ├── frontend/                ← Public site + admin static JS
│       ├── rac/                     ← RAC dispatch stack
│       ├── od_workspace/
│       ├── tools/wa_booking_ingest/
│       └── tests/                   ← unittest suites (disposable DB)
└── (sibling) shree_maruthi_travels_app_v0.1_source/  ← Older Flutter source; not the active app
```

**Active mobile app path:** `smt-invoice-generator-main/driver_app/`  
**Active backend path:** `…/shree-maruthi-travels-main/shree-maruthi-travels-main/backend/`

---

## 4. Business workflow (shared PostgreSQL register)

Authoritative lifecycle (same tables for all three apps):

1. **Create booking** — Supervisor creates retail/company booking, **or** Client creates `origin=client_request` (starts `unassigned`).
2. **Assign** — Supervisor assigns verified + active driver (optional vehicle). Branch / company / verification rules enforced in backend.
3. **Driver accept / reject** — Driver app (or supervisor ops actions). Reject → staff notified → reassign.
4. **Start / complete** — Driver records km readings; trip session updated.
5. **Finance** — Completed company work appears in billable bookings → invoice → payments → payouts / expenses.
6. **Notifications** — In-app only (poll). Driver→client alerts are **owner-mediated** after duty writes (driver cannot `EXECUTE post_client_notification`).

Soft-retry: identical unassigned client requests within **2 minutes** return existing booking with `already: true`.

---

## 5. What is DONE

### 5.1 Backend / PostgreSQL platform

| Area | Status |
|------|--------|
| Schema + RLS baseline (`001`+) | Done |
| Branch seed, staff identity | Done |
| Driver verification (Revision 8) | Done |
| Duty assignment + trip lifecycle | Done |
| Finance (invoices, payments, payouts, expenses, `invoice_balances`) | Done |
| Driver app APIs + grants (`010`) | Done (see local grant gap below) |
| Client portal APIs (`011`) | Done |
| Driver booking lock policies (`012`–`014`) | Done |
| Client duty status definer selects (`015`) | Done |
| App notifications + grants (`016`–`017`) | Done |
| Shared API contracts across apps | Done |
| Reports JSON + CSV | Done |
| Cross-app workflow tests | Done on disposable DB |
| Master Prompts 1–10 automated verification | Done on `smt_revision8_test` |
| Driver OTP APIs + migration **019** SQL | Code done; **019 not applied to `smt_dev`** |
| Client cancel fix migration **018** | SQL prepared; **not applied** (awaiting approval) |
| ETS packages / maintenance **020** | SQL present; treat as optional / verify before apply |

### 5.2 Supervisor Website (`/admin`)

| Capability | Status |
|------------|--------|
| Staff Google login / local loopback login | Done |
| Ops dashboard counts | Done |
| PostgreSQL Duties board (create, assign, lifecycle, cancel) | Done |
| PostgreSQL Finance board | Done |
| Drivers / vehicles / companies directories | Done |
| Reports tab + CSV | Done |
| Staff notifications | Done |
| Owner provisioning of driver/client logins | Done |
| RAC Management (JSON) | Preserved (separate stack) |
| ETS map | Simulator / SQLite — **not** live PG GPS |
| Invoice print layouts | Separate UI from PG ledger |

Docs: `SUPERVISOR_WEBSITE.md`, `REPORTING_AND_NOTIFICATIONS.md`.

### 5.3 Client Web Portal (`/client/`)

| Capability | Status |
|------------|--------|
| Email + password login (httpOnly cookie) | Done |
| Dashboard / bookings / trips / invoices / payments | Done |
| Create booking request | Done |
| Soft-retry duplicate protection | Done |
| Company isolation (RLS) | Done |
| Cancel unassigned booking | **Blocked** until migration **018** applied |
| Online payments | Out of scope |

Docs: `CLIENT_PORTAL.md`.

### 5.4 SMT Mobile — Driver Mode

| Capability | Status |
|------------|--------|
| Phone + password login | Done (local hash fallback if DB column grants missing) |
| Phone + OTP login / password reset | Done in code; needs WhatsApp bridge + preferably **019** |
| Session in `flutter_secure_storage` | Done |
| Duties list / detail / accept / reject / start / complete + km | Done |
| Notifications + mark read | Done |
| Payouts read | Done |
| Profile | Done |
| Isolation (cross-driver denial) | Verified in tests |

### 5.5 SMT Mobile — Supervisor Mode (Master Prompt 11)

| Phase | Delivered |
|-------|-----------|
| 1 | Combined APK: role select, driver + supervisor auth, mobile staff Bearer endpoints |
| 2 | Live ops dashboard, finance snapshot, alerts, 5-tab shell |
| 3 | Bookings list/filters, create, assign/reassign/unassign/start/complete/cancel, history |
| 4 | Drivers / vehicles / companies; owner verify/activate/provision; settlement peek |
| 5 | Finance dashboard, invoices issue/void, payouts mark paid, expenses |
| 6 | Notifications + reports runner |
| 7 | Pull-to-refresh, errors/retry, 401 → login, phone layouts |
| 8 | Tests / analyze / local commits / report |

Backend additions for mobile supervisor:

- `GET /api/admin/mobile/login-options`
- `POST /api/admin/mobile/local-login`
- `POST /api/admin/mobile/google`
- `GET /api/operations/assignable-drivers`
- `GET /api/operations/assignable-vehicles`

Docs: `MASTER_PROMPT_11_PHASE1_REPORT.md`, `MASTER_PROMPT_11_PHASES_2_8_REPORT.md`, `driver_app/README.md`.

### 5.6 Local OTP / password workaround (Nov 2026)

On Abhishek’s machine, `smt_dev` was missing:

1. Table `driver_auth_otps` (migration **019** not applied as postgres).
2. Column grants `GRANT SELECT/UPDATE (password_hash) ON users TO smt_owner` (from **010** / **011**) — selecting `password_hash` as `smt_owner` fails with `InsufficientPrivilege`.

**Mitigation shipped in backend (local-dev only):**

- `backend/local_driver_auth_store.py` + gitignored `backend/.local_driver_auth.json`
- Password hashes + OTP challenges can live in the local file store when PG OTP table / hash grants are missing
- `SMT_OTP_DEV_EXPOSE=yes` returns `dev_code` so the Flutter app auto-fills OTP when WhatsApp bridge is down

Use a disposable driver fixture for emulator testing. Keep its sign-in details outside Git.

**Proper fix still required for production / clean DB:** apply **010** grants (if missing) + **019** as postgres, run WhatsApp bridge, disable `SMT_OTP_DEV_EXPOSE`.

---

## 6. What is NOT done / blocked / next

| Priority | Item | Notes |
|----------|------|-------|
| High | Apply migration **018** on approved DBs | Fixes client cancel COMMIT privilege |
| High | Apply migration **019** on `smt_dev` / prod (approved) | Real OTP table; retire local OTP file fallback |
| High | Restore / verify `password_hash` column grants for `smt_owner` | From `010_driver_app.sql` / `011_client_portal.sql` |
| High | Production PostgreSQL cutover plan + owner approval | See `PRODUCTION_READINESS.md` — **not authorized yet** |
| Medium | Soft-retry concurrency safety | Documented; optional future migration |
| Medium | Physical device / full emulator UX acceptance | Debug APK was installed on Pixel 7 in local work; deepen E2E |
| Medium | Release APK rebuild when Gradle network OK | Offline debug APK path used previously |
| Medium | WhatsApp bridge always-on for real OTP | Default `WA_BRIDGE_URL=http://127.0.0.1:3100` |
| Low | SMS OTP provider | Explicitly not configured |
| Low | Push / WebSocket live updates | Polling only by design |
| Informational | Do not push to GitHub / deploy production without ask | Local commits only unless requested |

---

## 7. Auth model (do not weaken)

| App | Transport | Secret env | Identity resolution |
|-----|-----------|------------|---------------------|
| Supervisor web | Cookie `smt_staff` (+ Bearer) | `STAFF_TOKEN` | Allowlisted email → `users` owner/staff |
| Supervisor mobile | Bearer staff token | same | Same allowlist + `accepted_staff` |
| Driver | Bearer | `DRIVER_TOKEN` (fallback `STAFF_TOKEN`) | Token `uid`/`did` → `current_driver_id()` |
| Client | Cookie `smt_client` | `CLIENT_TOKEN` (fallback `STAFF_TOKEN`) | Token → `client_can_company` |

**Hard rules:**

- Never trust client-supplied user/driver/company IDs as proof of identity.
- Protected writes run in `authorized_transaction` → `app_begin` → `SET LOCAL ROLE`.
- Frontend never invents booking/finance status transitions.
- Driver and staff tokens use different salts (`smt-driver-v1` vs `smt-staff-v2`).

---

## 8. Environment & local run (Windows)

### 8.1 Constraints used in this workspace

- Python: `%LOCALAPPDATA%\smt-python\python.exe` (do not install system-wide / winget Python for this project)
- Node: v26.x available for RAC / tools
- `.env` is gitignored — never commit secrets; never echo secrets in docs/commits
- PowerShell: prefer here-strings / temp JSON files for `curl.exe` bodies (avoid broken `\"` escaping)
- Postgres migrations that `CREATE TABLE` / `GRANT` need **postgres superuser** — `smt_app` cannot apply them

### 8.2 Start backend

```powershell
cd "...\shree-maruthi-travels-main\shree-maruthi-travels-main"
& "$env:LOCALAPPDATA\smt-python\python.exe" backend\app.py
```

Typical: `http://127.0.0.1:5000` and LAN `http://192.168.x.x:5000`.

Critical env names (values live in `.env` only):

| Name | Role |
|------|------|
| `SMT_DEV_DATABASE_URL` | Local PG DSN (must include `127.0.0.1` or `localhost`) |
| `SMT_DEV_BOOTSTRAP_OWNER_ID` | Owner UUID for bootstrap / owner-mediated work |
| `STAFF_TOKEN` / `DRIVER_TOKEN` / `CLIENT_TOKEN` | Session signing (≥32 chars) |
| `SMT_MOBILE_LOCAL_LOGIN` | Allow staff local login from emulator when not loopback |
| `SMT_OTP_DEV_EXPOSE` | Local-only OTP `dev_code` in JSON |
| `WA_BRIDGE_URL` | WhatsApp bridge for OTP / messaging |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | Supervisor Google login |

Disposable test overlay (never point at production):

- `SMT_REVISION8_DISPOSABLE=yes`
- `SMT_REVISION8_DATABASE_URL=…/smt_revision8_test`

### 8.3 Start SMT Mobile

```powershell
cd "...\driver_app"
flutter pub get
# Emulator → host Flask:
flutter run --dart-define=API_BASE_URL=http://10.0.2.2:5000
# Physical device on LAN:
flutter run --dart-define=API_BASE_URL=http://192.168.x.x:5000
```

Package id: `com.shreemaruthitravels.driver_app`.

### 8.4 Migration apply pattern

See each `dev-db/*_APPLY.txt`. Example for OTP:

```text
psql -h 127.0.0.1 -U postgres -d smt_dev -v ON_ERROR_STOP=1 -f dev-db/019_driver_otp_auth.sql
```

Always prefer disposable `smt_revision8_test` first. Do not apply to production without explicit approval.

Ordered migrations: `001` → `020` (skip rollback scripts). Forward-only preference.

---

## 9. Key API map (quick)

### Driver

| Method | Path |
|--------|------|
| POST | `/api/driver/login` |
| POST | `/api/driver/otp/request` |
| POST | `/api/driver/otp/login` |
| POST | `/api/driver/otp/reset-password` |
| GET | `/api/driver/session`, `/dashboard`, `/duties`, `/notifications`, `/payouts` |
| POST/PATCH | duty accept / reject / start / complete (+ km) |

### Supervisor / operations

| Method | Path |
|--------|------|
| GET/POST | `/api/operations/bookings`, assign/reassign/unassign/cancel/start/complete |
| GET | `/api/operations/dashboard`, `/notifications`, assignable-drivers/vehicles |
| GET/POST | `/api/finance/*` |
| GET | `/api/reports/<name>` (+ `export=csv`) |
| POST | `/api/drivers|clients/<id>/login-account` |
| GET/POST | `/api/admin/mobile/login-options`, `local-login`, `google` |

### Client

| Method | Path |
|--------|------|
| POST | `/api/client/login`, `/logout` |
| GET/POST | `/api/client/bookings`, trips, invoices, payments, profile, support |

Internal result shape: `{ ok, error?, message?, … }` mapped via `shared_api_contracts.py`.

---

## 10. Flutter app structure (`driver_app/lib`)

| Area | Paths |
|------|-------|
| Entry / routing | `main.dart`, `routing/app_router.dart` |
| Auth | `screens/role_select_screen.dart`, `login_screen.dart`, `supervisor_login_screen.dart`, `state/auth_controller.dart` |
| Driver shell | `screens/home_shell.dart`, duties / payouts / notifications / profile |
| Supervisor shell | `screens/supervisor_shell.dart` + bookings / finance / masters / reports / notifications |
| APIs | `services/driver_api.dart`, `staff_api.dart`, `supervisor_api.dart`, `api_client.dart` |
| Config | `config/app_config.dart` (`API_BASE_URL` dart-define) |

---

## 11. Tests & verification baseline

Run against **disposable** DB only (`smt_revision8_test`).

Notable suites under backend `tests/`:

- `test_cross_app_workflows.py`
- `test_driver_app.py`, `test_client_portal.py`, `test_supervisor_website.py`
- `test_operations_bookings.py`, `test_operations_duty.py`, `test_operations_finance.py`
- `test_operations_reports.py`, `test_app_notifications.py`
- Revision 8 lock / verification suites

Flutter: `flutter test`, `flutter analyze` under `driver_app/`.

Master Prompt 9 audit: automated suites green on disposable DB.  
Master Prompt 10 acceptance: **Conclusion B** — development-complete for scope with outstanding client cancel + device/production items.

---

## 12. Related documentation index

| File | Contents |
|------|----------|
| `INTEGRATION.md` | Three-app shared backend architecture |
| `CROSS_APP_WORKFLOWS.md` | Lifecycle + notifications sync |
| `SUPERVISOR_WEBSITE.md` | `/admin` screens and APIs |
| `CLIENT_PORTAL.md` | Client portal |
| `REPORTING_AND_NOTIFICATIONS.md` | Reports + inboxes |
| `REVISION_8_DRIVER_VERIFICATION.md` | Driver verification rules |
| `DEVELOPMENT_COMPLETION_AUDIT.md` | Prompt 9 audit |
| `FINAL_ACCEPTANCE_REPORT.md` | Prompt 10 acceptance |
| `PRODUCTION_READINESS.md` | Deploy guide (approval-gated) |
| `PRODUCTION_ENV_CHECKLIST.md` | Env names |
| `POSTGRESQL_SCHEMA_PLAN.md` | Schema planning |
| `ETS_CORPORATE_FLEET.md` | ETS / fleet notes |
| `RAC_GPS_AND_PAYOUT_SLA.md` | RAC GPS / payout notes |
| `MASTER_PROMPT_11_PHASE1_REPORT.md` | Combined mobile auth |
| `MASTER_PROMPT_11_PHASES_2_8_REPORT.md` | Full supervisor mobile |
| `driver_app/README.md` | Mobile runbook |
| `dev-db/*_APPLY.txt` | How to apply each migration |

---

## 13. Codex working agreements (carry forward)

1. Prefer **forward-only** migrations; apply to disposable DB first; never touch production/`smt_dev` schema without approval.
2. Do **not** commit `.env`, tokens, or `.local_driver_auth.json`.
3. Do **not** invent SMS providers, weaken RLS, or merge RAC JSON into PG without a plan.
4. Preserve `/admin`, Client portal, RAC, Zoho, SQLite legacy paths unless explicitly scoped to change them.
5. When fixing auth: keep identity server-side; use `authorized_transaction`.
6. Mobile: one APK, two modes; Client stays web.
7. Local Python: use `%LOCALAPPDATA%\smt-python\python.exe`.
8. No git push / production deploy unless the user explicitly asks.
9. Affirmative, concrete progress updates; Abhishek is the primary engineer on this stack.

---

## 14. Suggested first Codex tasks

1. As postgres: apply **019** to `smt_revision8_test` then `smt_dev`; verify OTP without local file store.
2. As postgres: ensure `GRANT SELECT, UPDATE (password_hash) ON users TO smt_owner` (from 010/011); then retire password local-fallback for clean DBs.
3. Apply **018** on disposable DB; retest client cancel; then schedule `smt_dev` with approval.
4. Rebuild release APK with correct `API_BASE_URL`; full Pixel / physical device E2E.
5. Production cutover checklist walkthrough with owner (no deploy until signed off).

---

## 15. One-paragraph elevator summary

Shree Maruthi Travels is migrating from a Flask + SQLite/RAC/Zoho stack toward a **shared PostgreSQL operations register** powering three clients: the **Supervisor website**, a **corporate Client portal**, and a **single Flutter Android APK** with Driver and Supervisor modes. Booking → assign → trip → finance → notifications are implemented and verified on a disposable database; production cutover, migration **018** (client cancel), migration **019** (OTP table) on live `smt_dev`, password-hash grants, WhatsApp OTP delivery, and release-device hardening remain the main open work for the next development phase in Codex.
