"""ETS corporate fleet packages, contracts, and vehicle maintenance.

Uses existing companies / company_vehicles / company_drivers / ets_contracts.
Package money columns and vehicle_maintenance_logs require migration 020.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import math

import dev_postgres as pg

_MONEY = Decimal("0.01")
_CONTRACT_STATUSES = ("draft", "active", "paused", "ended")
_MAINT_CATEGORIES = (
    "service",
    "repair",
    "tyre",
    "battery",
    "insurance",
    "fitness",
    "permit",
    "cleaning",
    "other",
)


def _iso(value):
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def _num(value):
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _money(value, allow_zero=False):
    if value in (None, ""):
        return None
    try:
        amount = Decimal(str(value)).quantize(_MONEY)
    except (InvalidOperation, TypeError, ValueError):
        return False
    if not amount.is_finite():
        return False
    if amount < 0:
        return False
    if amount == 0 and not allow_zero:
        return False
    return amount


def _contract_contribution(package_amount, driver_pay):
    """Contract revenue less contractual driver pay, before fleet costs."""
    package = _num(package_amount) or 0.0
    driver = _num(driver_pay) or 0.0
    return round(package - driver, 2)


def _date(value, required=False):
    if value in (None, ""):
        return None if not required else False
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return False


def _schema_packages_ready(cur):
    cur.execute(
        """
        SELECT EXISTS (
            SELECT 1
            FROM pg_attribute a
            JOIN pg_class c ON c.oid = a.attrelid
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = 'public'
              AND c.relname = 'ets_contracts'
              AND a.attname = 'monthly_package_amount'
              AND a.attnum > 0 AND NOT a.attisdropped
        )
        """
    )
    return bool(cur.fetchone()[0])


def _schema_maintenance_ready(cur):
    cur.execute(
        """
        SELECT EXISTS (
            SELECT 1
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = 'public' AND c.relname = 'vehicle_maintenance_logs'
        )
        """
    )
    return bool(cur.fetchone()[0])


def _can_branch(cur, branch_id):
    cur.execute("SELECT staff_can_branch(%s::uuid)", (branch_id,))
    row = cur.fetchone()
    return bool(row and row[0])


def _branch_codes():
    # Only the app connection can read the branch directory. Operational rows
    # still come from the actor's transaction under its row-level policies.
    return {row["id"]: row["code"] for row in (pg.list_branches(include_inactive=True) or [])}


def ets_dashboard(user_id, branch_id=None):
    """Company-wise ETS board: vehicles, drivers, packages, maintenance due."""

    def work(cur):
        codes = _branch_codes()
        packages_ready = _schema_packages_ready(cur)
        maintenance_ready = _schema_maintenance_ready(cur)
        package_select = (
            "COALESCE((SELECT SUM(c.monthly_package_amount) "
            "FROM ets_contracts c WHERE c.company_id = co.id "
            "AND c.status = 'active' "
            "AND (sb.branch_id IS NULL OR c.branch_id = sb.branch_id)), 0), "
            "COALESCE((SELECT SUM(c.driver_monthly_pay) "
            "FROM ets_contracts c WHERE c.company_id = co.id "
            "AND c.status = 'active' "
            "AND (sb.branch_id IS NULL OR c.branch_id = sb.branch_id)), 0)"
            if packages_ready
            else "0::numeric, 0::numeric"
        )
        cur.execute(
            f"""
            WITH selected_branch AS (SELECT %s::uuid AS branch_id)
            SELECT co.id::text, co.name,
                   (SELECT COUNT(DISTINCT cv.vehicle_id)
                    FROM company_vehicles cv
                    JOIN vehicles v ON v.id = cv.vehicle_id
                    WHERE cv.company_id = co.id
                      AND (sb.branch_id IS NULL OR v.branch_id = sb.branch_id)) AS vehicle_count,
                   (SELECT COUNT(DISTINCT cd.driver_id)
                    FROM company_drivers cd
                    JOIN driver_branches db ON db.driver_id = cd.driver_id
                    WHERE cd.company_id = co.id
                      AND (sb.branch_id IS NULL OR db.branch_id = sb.branch_id)) AS driver_count,
                   (SELECT COUNT(*)
                    FROM ets_contracts c
                    WHERE c.company_id = co.id AND c.status = 'active'
                      AND (sb.branch_id IS NULL OR c.branch_id = sb.branch_id)) AS active_contracts,
                   {package_select},
                   (SELECT COUNT(*)
                    FROM bookings b
                    WHERE b.company_id = co.id
                      AND b.origin = 'ets_occurrence'
                      AND b.trip_date = CURRENT_DATE
                      AND (sb.branch_id IS NULL OR b.branch_id = sb.branch_id)) AS trips_today
            FROM companies co
            CROSS JOIN selected_branch sb
            WHERE EXISTS (
                SELECT 1 FROM company_branches cb
                WHERE cb.company_id = co.id
                  AND (sb.branch_id IS NULL OR cb.branch_id = sb.branch_id)
            )
            ORDER BY co.name
            """,
            (branch_id,),
        )
        companies = []
        for r in cur.fetchall():
            package_total = _num(r[5]) or 0.0
            driver_pay_total = _num(r[6]) or 0.0
            companies.append(
                {
                    "company_id": r[0],
                    "company_name": r[1],
                    "vehicle_count": int(r[2] or 0),
                    "driver_count": int(r[3] or 0),
                    "active_contracts": int(r[4] or 0),
                    "monthly_package_total": package_total,
                    "driver_monthly_pay_total": driver_pay_total,
                    "monthly_contract_contribution_before_vehicle_costs": _contract_contribution(
                        package_total, driver_pay_total
                    ),
                    "trips_today": int(r[7] or 0),
                }
            )

        maintenance_due = []
        docs_due = []
        if maintenance_ready:
            due_params = []
            due_branch = ""
            if branch_id:
                due_branch = "AND m.branch_id = %s::uuid"
                due_params.append(branch_id)
            cur.execute(
                f"""
                SELECT m.id::text, v.id::text, v.registration_number, v.model,
                       m.category, m.description, m.next_due_date, m.cost,
                       m.branch_id::text
                FROM vehicle_maintenance_logs m
                JOIN vehicles v ON v.id = m.vehicle_id
                WHERE m.next_due_date IS NOT NULL
                  AND m.next_due_date <= CURRENT_DATE + INTERVAL '30 days'
                  {due_branch}
                ORDER BY m.next_due_date ASC
                LIMIT 100
                """,
                due_params,
            )
            for r in cur.fetchall():
                maintenance_due.append(
                    {
                        "id": r[0],
                        "vehicle_id": r[1],
                        "registration_number": r[2],
                        "model": r[3],
                        "category": r[4],
                        "description": r[5],
                        "next_due_date": _iso(r[6]),
                        "cost": _num(r[7]),
                        "branch_code": codes.get(r[8]),
                        "overdue": bool(r[6] and r[6] < date.today()),
                    }
                )

        doc_params = []
        doc_branch = ""
        if branch_id:
            doc_branch = "AND v.branch_id = %s::uuid"
            doc_params.append(branch_id)
        cur.execute(
            f"""
            SELECT vd.id::text, v.id::text, v.registration_number, vd.doc_type,
                   vd.doc_number, vd.expiry_date, v.branch_id::text
            FROM vehicle_documents vd
            JOIN vehicles v ON v.id = vd.vehicle_id
            WHERE vd.expiry_date IS NOT NULL
              AND vd.expiry_date <= CURRENT_DATE + INTERVAL '45 days'
              {doc_branch}
            ORDER BY vd.expiry_date ASC
            LIMIT 100
            """,
            doc_params,
        )
        for r in cur.fetchall():
            docs_due.append(
                {
                    "document_id": r[0],
                    "vehicle_id": r[1],
                    "registration_number": r[2],
                    "doc_type": r[3],
                    "doc_number": r[4],
                    "expiry_date": _iso(r[5]),
                    "branch_code": codes.get(r[6]),
                    "overdue": bool(r[5] and r[5] < date.today()),
                }
            )

        return {
            "ok": True,
            "schema": {
                "packages": packages_ready,
                "maintenance": maintenance_ready,
            },
            "summary": {
                "companies": len(companies),
                "vehicles": sum(c["vehicle_count"] for c in companies),
                "drivers": sum(c["driver_count"] for c in companies),
                "active_contracts": sum(c["active_contracts"] for c in companies),
                "monthly_package_total": round(
                    sum(c["monthly_package_total"] for c in companies), 2
                ),
                "monthly_contract_contribution_before_vehicle_costs": round(
                    sum(
                        c["monthly_contract_contribution_before_vehicle_costs"]
                        for c in companies
                    ),
                    2,
                ),
                "maintenance_due": len(maintenance_due),
                "documents_due": len(docs_due),
            },
            "companies": companies,
            "maintenance_due": maintenance_due,
            "documents_due": docs_due,
        }

    return pg._actor_work(user_id, work)


def list_contracts(user_id, company_id=None, branch_id=None, status=None):
    def work(cur):
        codes = _branch_codes()
        packages_ready = _schema_packages_ready(cur)
        clauses = ["TRUE"]
        params = []
        if company_id:
            clauses.append("c.company_id = %s::uuid")
            params.append(company_id)
        if branch_id:
            clauses.append("c.branch_id = %s::uuid")
            params.append(branch_id)
        if status:
            clauses.append("c.status = %s")
            params.append(status)
        money_cols = (
            "c.monthly_package_amount, c.driver_monthly_pay, c.vehicle_count, c.notes,"
            if packages_ready
            else "NULL::numeric, NULL::numeric, NULL::integer, NULL::text,"
        )
        cur.execute(
            f"""
            SELECT c.id::text, c.company_id::text, co.name, c.branch_id::text,
                   c.route_name, c.planned_start, c.route_text, c.cab_type,
                   c.days_of_week, c.shift_start::text, c.shift_end::text,
                   c.active_from, c.active_until, c.status,
                   {money_cols}
                   (
                       SELECT count(*) FROM bookings bk
                       WHERE bk.contract_id = c.id AND bk.trip_date = CURRENT_DATE
                   )
            FROM ets_contracts c
            JOIN companies co ON co.id = c.company_id
            WHERE {" AND ".join(clauses)}
            ORDER BY co.name, c.route_name, c.active_from DESC
            LIMIT 300
            """,
            params,
        )
        items = []
        for r in cur.fetchall():
            items.append(
                {
                    "id": r[0],
                    "company_id": r[1],
                    "company_name": r[2],
                    "branch_id": r[3],
                    "branch_code": codes.get(r[3]),
                    "route_name": r[4],
                    "planned_start": r[5],
                    "route_text": r[6],
                    "cab_type": r[7],
                    "days_of_week": list(r[8] or []),
                    "shift_start": r[9],
                    "shift_end": r[10],
                    "active_from": _iso(r[11]),
                    "active_until": _iso(r[12]),
                    "status": r[13],
                    "monthly_package_amount": _num(r[14]),
                    "driver_monthly_pay": _num(r[15]),
                    "vehicle_count": r[16],
                    "notes": r[17],
                    "trips_today": int(r[18] or 0),
                }
            )
        return {"ok": True, "contracts": items, "schema_packages": packages_ready}

    return pg._actor_work(user_id, work)


def create_contract(user_id, payload):
    if not isinstance(payload, dict):
        return {"ok": False, "error": "invalid", "message": "Contract details are not valid."}
    company_id = pg._parse_uuid(payload.get("company_id"))
    branch_id = pg._parse_uuid(payload.get("branch_id"))
    if branch_id is None:
        # Accept branch code
        code = str(payload.get("branch") or payload.get("branch_code") or "").strip().upper()
        maps = pg._branch_maps()
        if maps and code in maps[0]:
            branch_id = maps[0][code]["id"]
    route_name = pg._clean_text(payload.get("route_name"))
    planned_start = pg._clean_text(payload.get("planned_start"))
    route_text = pg._clean_text(payload.get("route_text"))
    cab_type = pg._clean_text(payload.get("cab_type"))
    notes = pg._clean_text(payload.get("notes"))
    status = str(payload.get("status") or "draft").strip().lower()
    days = payload.get("days_of_week") or [1, 2, 3, 4, 5]
    if not isinstance(days, list):
        return {"ok": False, "error": "invalid", "message": "days_of_week must be a list."}
    try:
        days = [int(d) for d in days]
    except (TypeError, ValueError):
        return {"ok": False, "error": "invalid", "message": "days_of_week values are invalid."}
    if any(d < 1 or d > 7 for d in days):
        return {"ok": False, "error": "invalid", "message": "days_of_week must be 1..7."}
    shift_start = str(payload.get("shift_start") or "").strip()
    shift_end = str(payload.get("shift_end") or "").strip() or None
    active_from = _date(payload.get("active_from"), required=True)
    active_until = _date(payload.get("active_until"))
    package = _money(payload.get("monthly_package_amount"), allow_zero=True)
    driver_pay = _money(payload.get("driver_monthly_pay"), allow_zero=True)
    vehicle_count = payload.get("vehicle_count")
    if vehicle_count in (None, ""):
        vehicle_count = None
    else:
        try:
            vehicle_count = int(vehicle_count)
            if vehicle_count < 0:
                raise ValueError()
        except (TypeError, ValueError):
            return {"ok": False, "error": "invalid", "message": "vehicle_count is not valid."}

    if company_id is None or branch_id is None:
        return {"ok": False, "error": "invalid", "message": "Company and branch are required."}
    if not route_name:
        return {"ok": False, "error": "invalid", "message": "Route name is required."}
    if False in (planned_start, route_text, cab_type, notes, package, driver_pay, active_until):
        return {"ok": False, "error": "invalid", "message": "Contract details are not valid."}
    if active_from is False:
        return {"ok": False, "error": "invalid", "message": "active_from is required (YYYY-MM-DD)."}
    if status not in _CONTRACT_STATUSES:
        return {"ok": False, "error": "invalid", "message": "Contract status is not valid."}
    if not shift_start:
        return {"ok": False, "error": "invalid", "message": "shift_start is required (HH:MM)."}

    def work(cur):
        import psycopg

        if not _can_branch(cur, branch_id):
            return {"ok": False, "error": "forbidden", "message": "You cannot use this branch."}
        cur.execute(
            """
            SELECT 1 FROM company_branches
            WHERE company_id = %s::uuid AND branch_id = %s::uuid
            """,
            (company_id, branch_id),
        )
        if cur.fetchone() is None:
            return {
                "ok": False,
                "error": "invalid",
                "message": "That company is not enabled in this city.",
            }
        packages_ready = _schema_packages_ready(cur)
        contract_id = str(uuid.uuid4())
        cur.execute("SAVEPOINT ets_write")
        try:
            if packages_ready:
                cur.execute(
                    """
                    INSERT INTO ets_contracts (
                        id, company_id, branch_id, route_name, planned_start, route_text,
                        cab_type, days_of_week, shift_start, shift_end, active_from,
                        active_until, status, monthly_package_amount, driver_monthly_pay,
                        vehicle_count, notes
                    )
                    VALUES (
                        %s::uuid, %s::uuid, %s::uuid, %s, %s, %s,
                        %s, %s::smallint[], %s::time, %s::time, %s,
                        %s, %s, %s, %s, %s, %s
                    )
                    """,
                    (
                        contract_id,
                        company_id,
                        branch_id,
                        route_name,
                        planned_start,
                        route_text,
                        cab_type,
                        days,
                        shift_start,
                        shift_end,
                        active_from,
                        active_until,
                        status,
                        package,
                        driver_pay,
                        vehicle_count,
                        notes,
                    ),
                )
            else:
                cur.execute(
                    """
                    INSERT INTO ets_contracts (
                        id, company_id, branch_id, route_name, planned_start, route_text,
                        cab_type, days_of_week, shift_start, shift_end, active_from,
                        active_until, status
                    )
                    VALUES (
                        %s::uuid, %s::uuid, %s::uuid, %s, %s, %s,
                        %s, %s::smallint[], %s::time, %s::time, %s,
                        %s, %s
                    )
                    """,
                    (
                        contract_id,
                        company_id,
                        branch_id,
                        route_name,
                        planned_start,
                        route_text,
                        cab_type,
                        days,
                        shift_start,
                        shift_end,
                        active_from,
                        active_until,
                        status,
                    ),
                )
        except psycopg.Error as exc:
            cur.execute("ROLLBACK TO SAVEPOINT ets_write")
            cur.execute("RELEASE SAVEPOINT ets_write")
            message = getattr(getattr(exc, "diag", None), "message_primary", None) or str(exc)
            return {"ok": False, "error": "invalid", "message": message}
        cur.execute("RELEASE SAVEPOINT ets_write")
        return {
            "ok": True,
            "contract": {
                "id": contract_id,
                "company_id": str(company_id),
                "branch_id": str(branch_id),
                "route_name": route_name,
                "planned_start": planned_start,
                "route_text": route_text,
                "cab_type": cab_type,
                "days_of_week": days,
                "shift_start": shift_start,
                "shift_end": shift_end,
                "active_from": _iso(active_from),
                "active_until": _iso(active_until),
                "status": status,
                "monthly_package_amount": _num(package),
                "driver_monthly_pay": _num(driver_pay),
                "vehicle_count": vehicle_count,
                "notes": notes,
            },
        }

    return pg._actor_work(user_id, work)


def update_contract(user_id, contract_id, payload):
    contract_id = pg._parse_uuid(contract_id)
    if contract_id is None or not isinstance(payload, dict):
        return {"ok": False, "error": "invalid", "message": "Contract update is not valid."}

    def work(cur):
        import psycopg

        packages_ready = _schema_packages_ready(cur)
        cur.execute(
            "SELECT branch_id::text FROM ets_contracts WHERE id = %s::uuid",
            (contract_id,),
        )
        found = cur.fetchone()
        if found is None:
            return {"ok": False, "error": "not_found", "message": "Contract was not found."}
        if not _can_branch(cur, found[0]):
            return {"ok": False, "error": "forbidden", "message": "You cannot use this branch."}

        fields = []
        values = []
        mapping = {
            "route_name": ("route_name", lambda v: pg._clean_text(v)),
            "planned_start": ("planned_start", lambda v: pg._clean_text(v)),
            "route_text": ("route_text", lambda v: pg._clean_text(v)),
            "cab_type": ("cab_type", lambda v: pg._clean_text(v)),
            "notes": ("notes", lambda v: pg._clean_text(v)),
            "status": ("status", lambda v: str(v or "").strip().lower()),
            "shift_start": ("shift_start", lambda v: str(v or "").strip()),
            "shift_end": ("shift_end", lambda v: str(v or "").strip() or None),
            "active_from": ("active_from", lambda v: _date(v, required=True)),
            "active_until": ("active_until", lambda v: _date(v)),
            "monthly_package_amount": ("monthly_package_amount", lambda v: _money(v, True)),
            "driver_monthly_pay": ("driver_monthly_pay", lambda v: _money(v, True)),
            "vehicle_count": (
                "vehicle_count",
                lambda v: None if v in (None, "") else int(v),
            ),
        }
        for key, (column, caster) in mapping.items():
            if key not in payload:
                continue
            if key in ("monthly_package_amount", "driver_monthly_pay", "vehicle_count", "notes") and not packages_ready:
                continue
            try:
                value = caster(payload.get(key))
            except (TypeError, ValueError):
                return {"ok": False, "error": "invalid", "message": "%s is not valid." % key}
            if value is False:
                return {"ok": False, "error": "invalid", "message": "%s is not valid." % key}
            if key == "status" and value not in _CONTRACT_STATUSES:
                return {"ok": False, "error": "invalid", "message": "Contract status is not valid."}
            if key == "shift_start" and not value:
                return {"ok": False, "error": "invalid", "message": "shift_start is required."}
            if key in ("shift_start", "shift_end") and value:
                fields.append("%s = %%s::time" % column)
            elif key in ("active_from", "active_until"):
                fields.append("%s = %%s" % column)
            else:
                fields.append("%s = %%s" % column)
            values.append(value)
        if "days_of_week" in payload:
            days = payload.get("days_of_week") or []
            try:
                days = [int(d) for d in days]
            except (TypeError, ValueError):
                return {"ok": False, "error": "invalid", "message": "days_of_week is not valid."}
            if not days or any(d < 1 or d > 7 for d in days):
                return {"ok": False, "error": "invalid", "message": "days_of_week is not valid."}
            fields.append("days_of_week = %s::smallint[]")
            values.append(days)
        if not fields:
            return {"ok": False, "error": "invalid", "message": "No contract fields to update."}
        values.append(contract_id)
        cur.execute("SAVEPOINT ets_write")
        try:
            cur.execute(
                "UPDATE ets_contracts SET " + ", ".join(fields) + " WHERE id = %s::uuid",
                values,
            )
        except psycopg.Error as exc:
            cur.execute("ROLLBACK TO SAVEPOINT ets_write")
            cur.execute("RELEASE SAVEPOINT ets_write")
            message = getattr(getattr(exc, "diag", None), "message_primary", None) or str(exc)
            return {"ok": False, "error": "invalid", "message": message}
        cur.execute("RELEASE SAVEPOINT ets_write")
        return {"ok": True, "contract": {"id": str(contract_id), "updated": True}}

    return pg._actor_work(user_id, work)


def generate_contract_trips(user_id, contract_id, payload=None):
    """Generate ETS occurrence bookings for a date range via SQL helper."""
    contract_id = pg._parse_uuid(contract_id)
    payload = payload if isinstance(payload, dict) else {}
    date_from = _date(payload.get("from") or payload.get("date_from"), required=True)
    date_to = _date(payload.get("to") or payload.get("date_to"), required=True)
    if contract_id is None:
        return {"ok": False, "error": "not_found", "message": "Contract was not found."}
    if date_from is False or date_to is False:
        return {"ok": False, "error": "invalid", "message": "from/to dates are required."}
    if date_to < date_from:
        return {"ok": False, "error": "invalid", "message": "to must be on or after from."}
    if (date_to - date_from).days > 62:
        return {"ok": False, "error": "invalid", "message": "Generate at most 62 days at a time."}

    def work(cur):
        import psycopg

        cur.execute(
            """
            SELECT id::text, branch_id::text, status
            FROM ets_contracts WHERE id = %s::uuid
            """,
            (contract_id,),
        )
        found = cur.fetchone()
        if found is None:
            return {"ok": False, "error": "not_found", "message": "Contract was not found."}
        if not _can_branch(cur, found[1]):
            return {"ok": False, "error": "forbidden", "message": "You cannot use this branch."}
        if found[2] not in ("active", "draft"):
            return {
                "ok": False,
                "error": "conflict",
                "message": "Only draft/active contracts can generate trips.",
            }
        cur.execute("SAVEPOINT ets_write")
        try:
            cur.execute(
                "SELECT generate_ets_occurrences(%s::uuid, %s::date, %s::date)",
                (contract_id, date_from, date_to),
            )
            inserted = cur.fetchone()[0]
        except psycopg.Error as exc:
            cur.execute("ROLLBACK TO SAVEPOINT ets_write")
            cur.execute("RELEASE SAVEPOINT ets_write")
            message = getattr(getattr(exc, "diag", None), "message_primary", None) or str(exc)
            return {"ok": False, "error": "invalid", "message": message}
        cur.execute("RELEASE SAVEPOINT ets_write")
        return {
            "ok": True,
            "contract_id": found[0],
            "inserted": int(inserted or 0),
            "from": _iso(date_from),
            "to": _iso(date_to),
        }

    return pg._actor_work(user_id, work)


def list_maintenance(user_id, vehicle_id=None, branch_id=None):
    def work(cur):
        codes = _branch_codes()
        if not _schema_maintenance_ready(cur):
            return {
                "ok": False,
                "error": "unavailable",
                "message": "Apply migration 020 to enable maintenance logs.",
            }
        clauses = ["TRUE"]
        params = []
        if vehicle_id:
            clauses.append("m.vehicle_id = %s::uuid")
            params.append(vehicle_id)
        if branch_id:
            clauses.append("m.branch_id = %s::uuid")
            params.append(branch_id)
        cur.execute(
            f"""
            SELECT m.id::text, m.vehicle_id::text, v.registration_number, v.model,
                   m.branch_id::text, m.service_date, m.category, m.description,
                   m.cost, m.odometer_km, m.next_due_date, m.vendor_name, m.created_at
            FROM vehicle_maintenance_logs m
            JOIN vehicles v ON v.id = m.vehicle_id
            WHERE {" AND ".join(clauses)}
            ORDER BY m.service_date DESC, m.created_at DESC
            LIMIT 300
            """,
            params,
        )
        items = [
            {
                "id": r[0],
                "vehicle_id": r[1],
                "registration_number": r[2],
                "model": r[3],
                "branch_id": r[4],
                "branch_code": codes.get(r[4]),
                "service_date": _iso(r[5]),
                "category": r[6],
                "description": r[7],
                "cost": _num(r[8]),
                "odometer_km": _num(r[9]),
                "next_due_date": _iso(r[10]),
                "vendor_name": r[11],
                "created_at": _iso(r[12]),
            }
            for r in cur.fetchall()
        ]
        return {"ok": True, "maintenance": items}

    return pg._actor_work(user_id, work)


def create_maintenance(user_id, payload):
    if not isinstance(payload, dict):
        return {"ok": False, "error": "invalid", "message": "Maintenance details are not valid."}
    vehicle_id = pg._parse_uuid(payload.get("vehicle_id"))
    category = str(payload.get("category") or "").strip().lower()
    description = pg._clean_text(payload.get("description"))
    vendor_name = pg._clean_text(payload.get("vendor_name"))
    service_date = _date(payload.get("service_date") or date.today().isoformat(), required=True)
    next_due = _date(payload.get("next_due_date"))
    cost = _money(payload.get("cost"), allow_zero=True)
    odometer = payload.get("odometer_km")
    if odometer in (None, ""):
        odometer = None
    else:
        try:
            odometer = float(odometer)
            if odometer < 0:
                raise ValueError()
        except (TypeError, ValueError):
            return {"ok": False, "error": "invalid", "message": "odometer_km is not valid."}
    if vehicle_id is None:
        return {"ok": False, "error": "invalid", "message": "Vehicle is required."}
    if category not in _MAINT_CATEGORIES:
        return {"ok": False, "error": "invalid", "message": "Maintenance category is not valid."}
    if not description:
        return {"ok": False, "error": "invalid", "message": "Description is required."}
    if False in (service_date, next_due, cost, vendor_name):
        return {"ok": False, "error": "invalid", "message": "Maintenance details are not valid."}

    def work(cur):
        import psycopg

        if not _schema_maintenance_ready(cur):
            return {
                "ok": False,
                "error": "unavailable",
                "message": "Apply migration 020 to enable maintenance logs.",
            }
        cur.execute(
            "SELECT branch_id::text FROM vehicles WHERE id = %s::uuid",
            (vehicle_id,),
        )
        found = cur.fetchone()
        if found is None:
            return {"ok": False, "error": "not_found", "message": "Vehicle was not found."}
        branch_id = found[0]
        if not _can_branch(cur, branch_id):
            return {"ok": False, "error": "forbidden", "message": "You cannot use this branch."}
        log_id = str(uuid.uuid4())
        cur.execute("SAVEPOINT ets_write")
        try:
            cur.execute(
                """
                INSERT INTO vehicle_maintenance_logs (
                    id, vehicle_id, branch_id, service_date, category, description,
                    cost, odometer_km, next_due_date, vendor_name, created_by
                )
                VALUES (
                    %s::uuid, %s::uuid, %s::uuid, %s, %s, %s,
                    %s, %s, %s, %s, %s::uuid
                )
                """,
                (
                    log_id,
                    vehicle_id,
                    branch_id,
                    service_date,
                    category,
                    description,
                    cost,
                    odometer,
                    next_due,
                    vendor_name,
                    user_id,
                ),
            )
        except psycopg.Error as exc:
            cur.execute("ROLLBACK TO SAVEPOINT ets_write")
            cur.execute("RELEASE SAVEPOINT ets_write")
            message = getattr(getattr(exc, "diag", None), "message_primary", None) or str(exc)
            return {"ok": False, "error": "invalid", "message": message}
        cur.execute("RELEASE SAVEPOINT ets_write")
        return {
            "ok": True,
            "maintenance": {
                "id": log_id,
                "vehicle_id": str(vehicle_id),
                "branch_id": str(branch_id),
                "service_date": _iso(service_date),
                "category": category,
                "description": description,
                "cost": _num(cost),
                "odometer_km": odometer,
                "next_due_date": _iso(next_due),
                "vendor_name": vendor_name,
            },
        }

    return pg._actor_work(user_id, work)


def company_fleet(user_id, company_id):
    """Vehicles and drivers linked to one corporate ETS client."""
    company_id = pg._parse_uuid(company_id)
    if company_id is None:
        return {"ok": False, "error": "not_found", "message": "Company was not found."}

    def work(cur):
        cur.execute("SELECT id::text, name FROM companies WHERE id = %s::uuid", (company_id,))
        company = cur.fetchone()
        if company is None:
            return {"ok": False, "error": "not_found", "message": "Company was not found."}
        codes = _branch_codes()
        cur.execute(
            """
            SELECT v.id::text, v.registration_number, v.model, v.fuel_type, v.is_ev,
                   v.status, v.branch_id::text, d.display_name
            FROM company_vehicles cv
            JOIN vehicles v ON v.id = cv.vehicle_id
            LEFT JOIN drivers d ON d.id = v.usual_driver_id
            WHERE cv.company_id = %s::uuid
            ORDER BY v.registration_number
            """,
            (company_id,),
        )
        vehicles = [
            {
                "id": r[0],
                "registration_number": r[1],
                "model": r[2],
                "fuel_type": r[3],
                "is_ev": bool(r[4]),
                "status": r[5],
                "branch_code": codes.get(r[6]),
                "usual_driver": r[7],
            }
            for r in cur.fetchall()
        ]
        cur.execute(
            """
            SELECT d.id::text, d.display_name, d.phone, d.active,
                   ARRAY(SELECT db.branch_id::text FROM driver_branches db WHERE db.driver_id = d.id)
            FROM company_drivers cd
            JOIN drivers d ON d.id = cd.driver_id
            WHERE cd.company_id = %s::uuid
            ORDER BY d.display_name
            """,
            (company_id,),
        )
        drivers = [
            {
                "id": r[0],
                "display_name": r[1],
                "phone": r[2],
                "active": bool(r[3]),
                "branch_code": min((codes[bid] for bid in r[4] if bid in codes), default=None),
            }
            for r in cur.fetchall()
        ]
        return {
            "ok": True,
            "company": {"id": company[0], "name": company[1]},
            "vehicles": vehicles,
            "drivers": drivers,
        }

    return pg._actor_work(user_id, work)
