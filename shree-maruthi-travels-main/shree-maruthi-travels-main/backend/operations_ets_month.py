"""Monthly contract terms, staff-entered amounts and actual cost allocations."""
import calendar
import re
from datetime import date
from decimal import Decimal, InvalidOperation

import dev_postgres as pg


def month_dates(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}", value):
        return None
    try:
        start = date.fromisoformat(value + "-01")
        return start, start.replace(day=calendar.monthrange(start.year, start.month)[1])
    except ValueError:
        return None


def _invalid(message):
    return {"ok": False, "error": "invalid", "message": message}


def _entries_ready(cur):
    cur.execute("SELECT to_regclass('public.ets_month_entries') IS NOT NULL "
                "AND to_regclass('public.ets_cost_allocations') IS NOT NULL")
    return cur.fetchone()[0]


def _amount(value):
    try:
        n = Decimal(str(value))
        if n.is_finite() and 0 <= n <= Decimal("9999999999.99") and n == n.quantize(Decimal(".01")):
            return n
    except (ValueError, InvalidOperation):
        pass
    return None


def monthly_amounts(start, end, active_from, active_until, status, package, pay, entered):
    if entered is not None:
        return "Staff entry", entered[0], entered[1]
    if active_from > start or (active_until and active_until < end):
        return "Partial month", None, None
    if status == "paused" or (status == "ended" and not active_until) or package is None or pay is None:
        return "Needs review", None, None
    return "Monthly terms", package, pay


def report(user_id, month, branch_id=None):
    dates = month_dates(month)
    if not dates:
        return _invalid("Choose a calendar month.")
    start, end = dates

    def work(cur):
        from operations_ets import _schema_packages_ready, _schema_maintenance_ready
        if not _schema_packages_ready(cur) or not _schema_maintenance_ready(cur):
            return {"ok": False, "error": "unavailable", "message": "ETS package and maintenance tables are required."}
        ready = _entries_ready(cur)
        cur.execute("""
            SELECT c.id::text, co.name, c.route_name, c.active_from, c.active_until, c.status,
                   c.monthly_package_amount, c.driver_monthly_pay, c.company_id::text, c.branch_id::text
              FROM ets_contracts c JOIN companies co ON co.id = c.company_id
             WHERE c.active_from <= %s AND (c.active_until IS NULL OR c.active_until >= %s)
               AND c.status <> 'draft' AND (%s::uuid IS NULL OR c.branch_id = %s::uuid)
             ORDER BY co.name, c.route_name, c.id
        """, (end, start, branch_id, branch_id))
        contracts = cur.fetchall()
        entries, shares = {}, {}
        if ready:
            cur.execute("""
                SELECT e.contract_id::text, e.revenue, e.driver_pay FROM ets_month_entries e
                JOIN ets_contracts c ON c.id = e.contract_id
                WHERE e.month_start = %s AND (%s::uuid IS NULL OR c.branch_id = %s::uuid)
            """, (start, branch_id, branch_id))
            entries = {cid: (rev, pay) for cid, rev, pay in cur.fetchall()}
            cur.execute("""
                SELECT a.contract_id::text, a.maintenance_id::text, a.expense_id::text, a.amount
                FROM ets_cost_allocations a
                LEFT JOIN vehicle_maintenance_logs m ON m.id = a.maintenance_id
                LEFT JOIN expenses e ON e.id = a.expense_id
                WHERE COALESCE(m.service_date, e.expense_date) BETWEEN %s AND %s
                  AND e.status IS DISTINCT FROM 'cancelled'
                  AND (%s::uuid IS NULL OR COALESCE(m.branch_id, e.branch_id) = %s::uuid)
            """, (start, end, branch_id, branch_id))
            for cid, mid, eid, amount in cur.fetchall():
                shares.setdefault(("maintenance" if mid else "expense", mid or eid), {})[cid] = amount
        cur.execute("""
            SELECT 'maintenance', m.id::text, m.branch_id::text, NULL::text, m.service_date,
                   m.category, m.description, m.cost, v.registration_number, 'logged'
            FROM vehicle_maintenance_logs m JOIN vehicles v ON v.id = m.vehicle_id
            WHERE m.service_date BETWEEN %s AND %s AND (%s::uuid IS NULL OR m.branch_id = %s::uuid)
            UNION ALL
            SELECT 'expense', e.id::text, e.branch_id::text, e.company_id::text, e.expense_date,
                   e.category, e.description, e.amount, NULL, e.status
            FROM expenses e WHERE e.expense_date BETWEEN %s AND %s AND e.status <> 'cancelled'
              AND (%s::uuid IS NULL OR e.branch_id = %s::uuid)
            ORDER BY 5, 1, 2
        """, (start, end, branch_id, branch_id) * 2)
        costs, allocated, review = [], {}, set()
        for kind, sid, branch, company, day, category, desc, cost, vehicle, status in cur.fetchall():
            split = shares.get((kind, sid), {})
            total = sum(split.values(), Decimal(0))
            remaining = cost - total if cost is not None else None
            if remaining is not None and remaining < 0:
                review.update(cid for cid, amount in split.items() if amount)
            for cid, amount in split.items():
                allocated[cid] = allocated.get(cid, Decimal(0)) + amount
            costs.append(dict(kind=kind, id=sid, branch=branch, company=company, day=day.isoformat(),
                              category=category, description=desc, cost=cost, vehicle=vehicle, status=status,
                              shares=split, unallocated=remaining))
        rows = []
        for cid, company, route, begin, finish, status, package, pay, company_id, branch in contracts:
            basis, revenue, salary = monthly_amounts(start, end, begin, finish, status, package, pay, entries.get(cid))
            actual_cost = allocated.get(cid, Decimal(0))
            contribution = revenue - salary - actual_cost if revenue is not None and cid not in review else None
            rows.append(dict(id=cid, company=company, company_id=company_id, branch=branch, route=route,
                             active_from=begin.isoformat(), active_until=finish.isoformat() if finish else None,
                             agreed_package=package, agreed_driver_pay=pay, basis=basis, revenue=revenue,
                             driver_pay=salary, allocated_cost=actual_cost, contribution=contribution,
                             allocation_review=cid in review))
        companies = {}
        for row in rows:
            totals = companies.setdefault(row["company_id"], dict(company=row["company"], contracts=0,
                                             pending=0, contribution=Decimal(0)))
            totals["contracts"] += 1
            if row["contribution"] is None:
                totals["pending"] += 1
                totals["contribution"] = None
            elif not totals["pending"]:
                totals["contribution"] += row["contribution"]
        cur.execute("""
            SELECT c.id::text, co.name, c.route_name, v.id::text, v.registration_number,
                   COUNT(*), COUNT(DISTINCT b.trip_date), SUM(dr.driver_hours)
              FROM bookings b
              JOIN ets_contracts c ON c.id = b.contract_id
              JOIN companies co ON co.id = c.company_id
              JOIN booking_assignments a ON a.booking_id = b.id AND a.status = 'completed'
              JOIN vehicles v ON v.id = a.vehicle_id
              LEFT JOIN duty_readings dr ON dr.booking_id = b.id
             WHERE b.origin = 'ets_occurrence' AND b.status = 'completed'
               AND b.trip_date BETWEEN %s AND %s AND (%s::uuid IS NULL OR b.branch_id = %s::uuid)
             GROUP BY c.id, co.name, c.route_name, v.id, v.registration_number
             ORDER BY co.name, c.route_name, v.registration_number
        """, (start, end, branch_id, branch_id))
        utilization = [dict(contract_id=cid, company=company, route=route, vehicle_id=vid,
                            registration=reg, trips=trips, service_days=days, recorded_hours=hours)
                       for cid, company, route, vid, reg, trips, days, hours in cur.fetchall()]
        return {"ok": True, "month": month, "entries_available": ready, "contracts": rows, "costs": costs,
                "companies": list(companies.values()), "utilization": utilization}

    return pg._actor_work(user_id, work)


def save(user_id, contract_id, month, data):
    dates, cid = month_dates(month), pg._parse_uuid(contract_id)
    if not dates or not cid or not isinstance(data, dict):
        return _invalid("Choose a contract and a calendar month.")
    start, end = dates
    reason = data.get("reason")
    if not isinstance(reason, str) or not reason.strip() or len(reason) > 500:
        return _invalid("Enter a reason of up to 500 characters.")
    reason = reason.strip()
    kind = data.get("kind")
    if kind == "terms":
        revenue, pay = _amount(data.get("revenue")), _amount(data.get("driver_pay"))
        if revenue is None or pay is None:
            return _invalid("Enter both monthly amounts in INR, to the nearest paisa.")
    elif kind in ("maintenance", "expense"):
        sid, amount = pg._parse_uuid(data.get("source_id")), _amount(data.get("amount"))
        if not sid or amount is None:
            return _invalid("Choose a cost record and enter an INR amount.")
    else:
        return _invalid("Unknown monthly entry type.")

    def work(cur):
        if not _entries_ready(cur):
            return {"ok": False, "error": "unavailable", "message": "Monthly entries require migration 022."}
        cur.execute("""SELECT branch_id::text, company_id::text, active_from, active_until FROM ets_contracts
                       WHERE id = %s AND status <> 'draft' AND active_from <= %s
                         AND (active_until IS NULL OR active_until >= %s) FOR SHARE""", (cid, end, start))
        contract = cur.fetchone()
        if contract is None:
            return _invalid("Contract is unavailable for this month.")
        branch, company, begin, finish = contract
        if kind == "terms":
            cur.execute("""INSERT INTO ets_month_entries (contract_id, month_start, revenue, driver_pay, reason)
                           VALUES (%s,%s,%s,%s,%s) ON CONFLICT (contract_id, month_start) DO UPDATE
                           SET revenue=excluded.revenue, driver_pay=excluded.driver_pay, reason=excluded.reason""",
                        (cid, start, revenue, pay, reason))
            detail = f"Revenue INR {revenue}, driver pay INR {pay}"
        else:
            # Serialize all splits of this receipt. Recheck its balance under the same lock.
            if kind == "maintenance":
                cur.execute("""SELECT cost, service_date, branch_id::text, NULL FROM vehicle_maintenance_logs
                               WHERE id = %s FOR UPDATE""", (sid,))
                column = "maintenance_id"
            else:
                cur.execute("""SELECT amount, expense_date, branch_id::text, company_id::text FROM expenses
                               WHERE id = %s AND status <> 'cancelled' FOR UPDATE""", (sid,))
                column = "expense_id"
            source = cur.fetchone()
            if (not source or source[0] is None or source[2] != branch or source[3] not in (None, company)
                    or not max(start, begin) <= source[1] <= min(end, finish or end)):
                return _invalid("Cost is unavailable for this contract and month.")
            cur.execute(f"SELECT COALESCE(SUM(amount), 0) FROM ets_cost_allocations "
                        f"WHERE {column} = %s AND contract_id <> %s", (sid, cid))
            if amount + cur.fetchone()[0] > source[0]:
                return _invalid("The allocations would exceed the recorded cost.")
            cur.execute(f"INSERT INTO ets_cost_allocations (contract_id, {column}, amount) VALUES (%s,%s,%s) "
                        f"ON CONFLICT ({column}, contract_id) DO UPDATE SET amount=excluded.amount", (cid, sid, amount))
            detail = f"{kind} {sid} allocated INR {amount}"
        cur.execute("""INSERT INTO audit_logs (actor_user_id, branch_id, action, entity_name, entity_id, summary)
                       VALUES (%s,%s,'ets.month_entry','ets_contracts',%s,%s)""",
                    (user_id, branch, cid, f"{month}: {detail}. {reason}"))
        return {"ok": True}

    return pg._actor_work(user_id, work)
