# Database Migration Status

Updated: 2026-11-29

## Earlier disposable database preflight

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

## Migration decisions

- Do not reapply 018, 019, or 020 to `smt_revision8_test`; their selected effects are already present.
- Do not apply any migration to `smt_dev` or production during this work without a separate explicit review and approval.
- Any new migration must document affected objects/roles, forward and rollback approach, backup expectations, and disposable-DB acceptance before apply.

## Applied to the disposable database

| File | Purpose | State | Review gate |
|---|---|---|---|
| `dev-db/021_gps_client_event_id.sql` | Per-session event UUID for GPS retry | Applied and independently verified on `smt_revision8_test` | Backup and rollback notes in 021_APPLY_gps_client_event_id.txt |
| `dev-db/022_ets_month_entries.sql` | Staff-entered monthly revenue/pay and receipt allocations | Applied and independently verified on `smt_revision8_test` | Backup, roles and rollback in 022_APPLY_ets_month_entries.txt |

On 29 November 2026 the authenticated local pgAdmin session created a custom-format backup. PostgreSQL 16 restored the archive into a fresh cluster on a separate loopback port. The source and restore matched on all 42 public table names and their individual row counts, totaling 5,818 rows. The operator then applied 021 and 022 in a single transaction with a database, role, address, port and pre-migration schema check. A separate application connection verified the UUID column, valid unique partial index, both new tables, forced row-level security, staff policies and insert privileges.

The private archive and verification receipt are under `%LOCALAPPDATA%\SMT\backups\20261129T0325513700016Z`. The receipt records the archive and migration SHA-256 digests. The application role exercised the resulting writes through Flask. [Test evidence](TESTING_REGISTER.md)
