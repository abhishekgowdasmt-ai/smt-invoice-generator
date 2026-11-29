"""Run ETS and finance reads on the loopback revision-8 test database only.

Checks SQL and grants for both staff roles. A synthetic actor exercises the
no-identity case. This does not certify login or visibility of seeded rows.
"""
import sys
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import psycopg
from dotenv import dotenv_values
from psycopg.conninfo import conninfo_to_dict, make_conninfo

APP_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_ROOT / "backend"))
import dev_postgres as pg
import operations_ets as ets
import operations_ets_month as ets_month
import operations_finance as finance


def run():
    config = dotenv_values(APP_ROOT / ".env", interpolate=False)
    source = conninfo_to_dict(config.get("SMT_REVISION8_DATABASE_URL") or config["SMT_DEV_DATABASE_URL"])
    if source.get("host") not in ("127.0.0.1", "localhost") or source.get("user") != "smt_app":
        raise ValueError("Expected a local smt_app connection.")
    dsn = make_conninfo(host="127.0.0.1", hostaddr="127.0.0.1", port=5432,
                        dbname="smt_revision8_test", user="smt_app",
                        password=source.get("password", ""), connect_timeout=4,
                        options="-c default_transaction_read_only=on -c statement_timeout=5000")
    with psycopg.connect(dsn) as conn, conn.cursor() as cur:
        cur.execute("SELECT current_database(), current_user, host(inet_server_addr()), "
                    "current_setting('transaction_read_only')")
        name, role, address, read_only = cur.fetchone()
        if (name, role, address, read_only) != ("smt_revision8_test", "smt_app", "127.0.0.1", "on"):
            raise RuntimeError("Unexpected test connection.")
        cur.execute("SELECT EXISTS (SELECT 1 FROM pg_attribute WHERE attrelid = "
                    "'public.gps_positions'::regclass AND attname = 'client_event_id' AND NOT attisdropped), "
                    "to_regclass('public.gps_by_session_client_event_uq') IS NOT NULL")
        column, index = cur.fetchone()
        print(f"{name} read-only. GPS retry column present={column}, index present={index}")
        actor = str(uuid4())
        cur.execute("SELECT app_begin(%s::uuid)", (actor,))
        if cur.fetchone()[0] is not None:
            raise RuntimeError("Expected an unregistered actor.")
        cur.execute("SELECT set_config('app.user_id', %s, true)", (actor,))
        for role_sql in ("SET LOCAL ROLE smt_owner", "SET LOCAL ROLE smt_staff"):
            cur.execute(role_sql)
            with patch.object(pg, "local_development_dsn", return_value=dsn), \
                    patch.object(pg, "_actor_work", side_effect=lambda _, work: work(cur)):
                for branch in (None, str(uuid4())):
                    for label, read in (("dashboard", ets.ets_dashboard), ("contracts", ets.list_contracts),
                                        ("maintenance", ets.list_maintenance), ("payout SLA", finance.list_payout_sla)):
                        result = read(actor, branch_id=branch)
                        if not result.get("ok"):
                            raise RuntimeError(f"{label} unavailable")
                    report = ets_month.report(actor, "2026-11", branch_id=branch)
                    if not report.get("ok") or report["contracts"] or report["costs"]:
                        raise RuntimeError("Expected a monthly report with no records for an unregistered actor.")
                missing = str(uuid4())
                if finance._select_payout(cur, missing) is not None:
                    raise RuntimeError("Unexpected payout for an unknown ID.")
                quote = finance.quote_payout_from_rate(actor, {"booking_id": missing, "rate_mode": "km", "rate": 5})
                if quote.get("error") != "not_found":
                    raise RuntimeError("Expected an unknown booking to return not_found.")
                print(f"{role_sql.split()[-1]} passed ETS and SLA reads with and without a branch, payout review lookup and quote lookup")
            cur.execute("RESET ROLE")
        conn.rollback()


if __name__ == "__main__":
    try:
        run()
    except psycopg.OperationalError:
        sys.exit("Could not connect to the local disposable database as smt_app.")
