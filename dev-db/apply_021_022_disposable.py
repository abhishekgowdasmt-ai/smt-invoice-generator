"""Back up and restore-check the named local test database, then apply approved 021 and 022.

Uses libpq's normal postgres login. The source archive stays in the Windows
user's LocalAppData outside Git. Restore verification runs in a private,
temporary PostgreSQL cluster, on a separate loopback port.
"""
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import tempfile
from datetime import datetime, timezone

import psycopg
from psycopg import sql

TARGET = "smt_revision8_test"
BIN = Path(os.environ["ProgramFiles"]) / "PostgreSQL" / "16" / "bin"
HERE = Path(__file__).resolve().parent
SCRIPTS = [HERE / "021_gps_client_event_id.sql", HERE / "022_ets_month_entries.sql"]
HOST = "127.0.0.1"


def run(tool, args, *, env=None, quiet=False):
    subprocess.run([str(BIN / (tool + ".exe")), *map(str, args)], env=env, check=True,
                   stdout=subprocess.DEVNULL if quiet else None, timeout=600)


def connect(database, port=5432, password=None):
    opts = dict(host=HOST, hostaddr=HOST, dbname=database, port=port, user="postgres",
                connect_timeout=5, application_name="smt_disposable_migration")
    if password is not None:
        opts["password"] = password
    return psycopg.connect(**opts)


def check_target(conn):
    facts = conn.execute("""SELECT current_database(), current_user, host(inet_server_addr()),
                            inet_server_port(), current_setting('is_superuser')""").fetchone()
    if facts != (TARGET, "postgres", HOST, 5432, "on"):
        raise RuntimeError("Unexpected database or operator")


def table_counts(conn):
    tables = conn.execute("""SELECT tablename FROM pg_tables WHERE schemaname='public'
                             ORDER BY tablename""").fetchall()
    return {name: conn.execute(sql.SQL("SELECT count(*) FROM public.{}").format(
        sql.Identifier(name))).fetchone()[0] for (name,) in tables}


def restore_check(archive, counts, roles):
    temp_root = Path(tempfile.gettempdir()).resolve()
    scratch = Path(tempfile.mkdtemp(prefix="smt-backup-verify-", dir=temp_root)).resolve()
    if scratch.parent != temp_root or not scratch.name.startswith("smt-backup-verify-"):
        raise RuntimeError("Unexpected verification directory")
    data = scratch / "cluster"
    secret = secrets.token_urlsafe(40)
    password_file = scratch / "init-password"
    password_file.write_text(secret + "\n", encoding="ascii")
    with socket.socket() as sock:
        sock.bind((HOST, 0))
        port = sock.getsockname()[1]
    if port == 5432:
        raise RuntimeError("Unexpected restore port")
    started = False
    try:
        run("initdb", ["-D", data, "-U", "postgres", "--pwfile", password_file,
                       "--auth=scram-sha-256", "--encoding=UTF8"], quiet=True)
        password_file.unlink()
        run("pg_ctl", ["-D", data, "-l", scratch / "server.log", "-w", "start",
                       "-o", f"-h {HOST} -p {port}"], quiet=True)
        started = True
        with connect("postgres", port, secret) as conn:
            if Path(conn.execute("SHOW data_directory").fetchone()[0]).resolve() != data:
                raise RuntimeError("Unexpected restore cluster")
            for name, bypass in roles:
                conn.execute(sql.SQL("CREATE ROLE {} NOLOGIN {}").format(
                    sql.Identifier(name), sql.SQL("BYPASSRLS" if bypass else "NOBYPASSRLS")))
        env = {**os.environ, "PGHOSTADDR": HOST, "PGPASSWORD": secret}
        run("pg_restore", ["-w", "-h", HOST, "-p", port, "-U", "postgres",
                           "--exit-on-error", "--create", "-d", "postgres", archive], env=env)
        with connect(TARGET, port, secret) as conn:
            if table_counts(conn) != counts:
                raise RuntimeError("Restored table inventory or row counts differ")
    finally:
        if started:
            run("pg_ctl", ["-D", data, "-w", "-m", "fast", "stop"], quiet=True)
        shutil.rmtree(scratch)


def main():
    with connect(TARGET) as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        check_target(conn)
        ready = conn.execute("""SELECT to_regclass('public.gps_positions') IS NOT NULL
            AND to_regclass('public.ets_contracts') IS NOT NULL AND to_regclass('public.expenses') IS NOT NULL
            AND to_regclass('public.vehicle_maintenance_logs') IS NOT NULL
            AND to_regclass('public.gps_by_session_client_event_uq') IS NULL
            AND to_regclass('public.ets_month_entries') IS NULL AND to_regclass('public.ets_cost_allocations') IS NULL
            AND NOT EXISTS (SELECT 1 FROM pg_attribute WHERE attrelid='public.gps_positions'::regclass
                            AND attname='client_event_id' AND NOT attisdropped)""").fetchone()[0]
        if not ready:
            raise RuntimeError("Prerequisite missing or a migration object already exists; inspect before applying")
        counts = table_counts(conn)
        roles = conn.execute("SELECT rolname, rolbypassrls FROM pg_roles WHERE left(rolname,4)='smt_'").fetchall()
        if not roles:
            raise RuntimeError("Expected SMT database roles")
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        folder = Path(os.environ["LOCALAPPDATA"]) / "SMT" / "backups" / stamp
        folder.mkdir(parents=True, exist_ok=False)
        archive = folder / (TARGET + ".dump")
        snapshot = conn.execute("SELECT pg_export_snapshot()").fetchone()[0]
        source_args = ["-w", "-h", HOST, "-p", "5432", "-U", "postgres", "-d", TARGET]
        source_env = {**os.environ, "PGHOSTADDR": HOST}
        run("pg_dump", [*source_args, "-Fc", "--create", "--snapshot", snapshot, "-f", archive], env=source_env)
    print("Backup archive:", archive, flush=True)
    restore_check(archive, counts, roles)
    with archive.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    receipt = dict(database=TARGET, archive_sha256=digest, restored_public_tables=len(counts), applied=[])
    proof = folder / "verification.json"
    proof.write_text(json.dumps(receipt, indent=2))
    for script in SCRIPTS:
        with connect(TARGET) as conn:
            check_target(conn)
        run("psql", [*source_args, "-X", "-v", "ON_ERROR_STOP=1", "-f", script], env=source_env)
        receipt["applied"].append(dict(file=script.name, sha256=hashlib.sha256(script.read_bytes()).hexdigest()))
        proof.write_text(json.dumps(receipt, indent=2))
    print("Verified restore and applied both migrations. Receipt:", proof)


if __name__ == "__main__":
    try:
        main()
    except psycopg.OperationalError as exc:
        raise SystemExit("PostgreSQL connection failed: " + str(exc).splitlines()[0])
