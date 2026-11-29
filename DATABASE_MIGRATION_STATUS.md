# Database Migration Status

Updated: 2026-11-29

## Disposable database preflight

Target: `smt_revision8_test` on the local PostgreSQL instance. Connection was made through the repository's local development DSN with the database name explicitly changed in process; the session ran catalog-only queries inside `BEGIN TRANSACTION READ ONLY ... ROLLBACK`. No schema or application data was changed.

| Check | Observed |
|---|---|
| Database / role / timezone | `smt_revision8_test` / `smt_app` / `Asia/Kolkata` |
| Expected roles | `smt_app`, `smt_owner`, `smt_staff`, `smt_driver`, `smt_client`, `smt_definer` present |
| 018 effect | `assert_booking_consistent()` is `SECURITY DEFINER`, owner `smt_definer`, fixed `search_path=pg_catalog, public` |
| 019 effect | `public.driver_auth_otps` exists; RLS enabled; owner policy is present |
| Password-hash grants | `smt_owner` can SELECT and UPDATE `users.password_hash` |
| 020 package fields | All four package columns observed on `ets_contracts` |
| 020 maintenance | `vehicle_maintenance_logs` exists with RLS enabled and forced; staff policy present |
| Core RLS | `users`, `bookings`, and `booking_assignments` have RLS enabled and forced |
| Migration ledger | `public.schema_migrations` and `public.migrations` are absent; this preflight cannot enumerate a complete applied migration sequence |

The catalog entries above come from the earlier preflight. On 2026-11-27 read-only queries on loopback `smt_revision8_test` confirmed the 021 column and index and both 022 tables were absent. The `expenses` and `vehicle_maintenance_logs` prerequisites exist. `gps_positions` belongs to `postgres` and has forced RLS. The application login lacks owner membership and schema creation privileges. ETS and payout SELECTs executed under owner and staff roles. No migration was executed.

The preflight verifies selected outcomes, not every object from migrations 001–020. Migration 019 enables but does not force RLS on `driver_auth_otps`; the table is restricted to the owner policy and app access uses the owner workflow. Review ownership/grants in a broader security pass.

## Other databases

- `smt_dev`: not queried. The checked-in/local handoff reports missing 019 and password-hash grants, but that report is stale relative to this test DB and is not a verified current state.
- Production: not accessed.
- No migration was run in this session.

## Migration decisions

- Do not reapply 018, 019, or 020 to `smt_revision8_test`; their selected effects are already present.
- Do not apply any migration to `smt_dev` or production during this work without a separate explicit review and approval.
- Any new migration must document affected objects/roles, forward and rollback approach, backup expectations, and disposable-DB acceptance before apply.

## Approved for the disposable database

| File | Purpose | State | Review gate |
|---|---|---|---|
| `dev-db/021_gps_client_event_id.sql` | Per-session event UUID for GPS retry | Approved for `smt_revision8_test` only, awaiting operator login | Backup and rollback notes in 021_APPLY_gps_client_event_id.txt |
| `dev-db/022_ets_month_entries.sql` | Staff-entered monthly revenue/pay and receipt allocations | Approved for `smt_revision8_test` only, awaiting operator login | Backup, roles and rollback in 022_APPLY_ets_month_entries.txt |

The approved runner is `dev-db/apply_021_022_disposable.py`. The initial connection lacked a password. PostgreSQL also rejected the subsequent supplied credential for `postgres` at `127.0.0.1:5432/smt_revision8_test`. Neither attempt reached the backup or executed a migration. The disposable test configuration used by `tools/prompt10_acceptance_harness.py` authenticates as the application role and resolves its configured owner identity. The populated workflow tests passed through that identity. A working operator credential is still needed. On a successful run the tool archives the source database, restores it into a temporary loopback cluster, compares public table inventories and row counts, and records archive and migration checksums under `%LOCALAPPDATA%\SMT\backups`. New mobile samples send event IDs and the backend returns a clear pending-migration response until this schema exists. Existing clients without event IDs keep the legacy insert path.
