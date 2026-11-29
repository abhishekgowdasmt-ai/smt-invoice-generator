# ETS corporate fleet (packages + maintenance)

Built on the existing monorepo (website + Flask/Postgres). Does **not** use the Desktop demo Flutter shell.

Status update (2026-11-27): the monthly account board shows contract and company balances and vehicle use by completed duty. Partial months require staff-entered revenue and pay. Costs stay separate until staff allocate actual INR amounts. Calendar periods use contract dates. Current agreed terms can change over time; a saved monthly entry fixes the revenue and driver pay for that period. Saving entries and allocations requires pending migration 022.

## What was completed

### Schema (migration 020 — apply on disposable DB before testing)
- `dev-db/020_ets_packages_and_maintenance.sql`
- Extends `ets_contracts` with `monthly_package_amount`, `driver_monthly_pay`, `vehicle_count`, `notes`
- Adds `vehicle_maintenance_logs` (RLS + staff policies)

### Backend (`operations_ets.py` + `/api/ets/*` in `app.py`)
1. `GET /api/ets/dashboard` — companies, vehicles/drivers counts, package totals, maintenance due (30d), document expiry (45d)
2. `GET|POST /api/ets/contracts` — list / create (accepts branch code `BLR`/`HYD`)
3. `PATCH /api/ets/contracts/<id>` — update contract / package fields
4. `POST /api/ets/contracts/<id>/generate` — generate occurrence trips (`from`/`to`)
5. `GET|POST /api/ets/maintenance` — list / log service & repairs
6. `GET /api/ets/companies/<id>/fleet` — vehicles + drivers linked to one corporate client

APIs degrade gracefully if migration 020 is not applied yet (`schema.packages` / `schema.maintenance` flags on the dashboard).

### Website (admin portal)
- Sidebar **ETS** tab (`#pg-ets`)
- Summary cards, companies table, contracts table, maintenance due, document expiry
- Modals: new ETS contract, log maintenance
- Per-company fleet panel
- Generate trips action on each contract

## How to verify locally (when you start testing)

1. Apply `020_ets_packages_and_maintenance.sql` to a **disposable** Postgres DB only (not production).
2. Run Flask against that DB; sign in as owner/staff.
3. Open Admin → **ETS**.
4. Create a contract with monthly package + driver monthly pay → Refresh.
5. Link vehicles/drivers under Corporate Clients, then **View fleet**.
6. Log maintenance with a next-due date → appears under Maintenance due.
7. Generate trips for an active/draft contract (≤ 62 days).

## Not claimed
- Production DB migrate / deploy / GitHub push
- Outstation product
- Perfect map tiles for ETS (Live GPS tab still has the demo SVG map; RAC GPS board is separate and live)
