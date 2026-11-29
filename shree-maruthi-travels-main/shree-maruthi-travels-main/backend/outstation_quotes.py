"""Append-only manual quote records on the existing inquiry details field."""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from zoneinfo import ZoneInfo


def record_manual_quote(conn, inquiry_id, amount_value, notes, staff_email, now=None):
    try:
        amount = Decimal(str(amount_value).strip()).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
    except (InvalidOperation, ValueError, TypeError):
        return {"ok": False, "status": 400, "error": "Enter a valid quote amount in INR."}
    if not amount.is_finite() or amount <= 0 or amount > Decimal("10000000.00"):
        return {
            "ok": False,
            "status": 400,
            "error": "Quote amount must be between INR 0.01 and INR 10,000,000.",
        }
    if not isinstance(notes, str) or len(notes) > 1000:
        return {"ok": False, "status": 400, "error": "Quote notes must be at most 1,000 characters."}
    notes = " ".join(notes.split())

    conn.execute("BEGIN IMMEDIATE")
    try:
        row = conn.execute(
            "SELECT service_type, details FROM inquiries WHERE id = ?",
            (inquiry_id,),
        ).fetchone()
        if row is None:
            conn.rollback()
            return {"ok": False, "status": 404, "error": "Inquiry was not found."}
        if (row[0] or "").strip().lower() != "outstation":
            conn.rollback()
            return {
                "ok": False,
                "status": 400,
                "error": "Manual quotes are available only for outstation requests.",
            }

        details = row[1] or ""
        quote_number = details.count("[MANUAL OUTSTATION QUOTE") + 1
        quoted_at = (now or datetime.now(ZoneInfo("Asia/Kolkata"))).strftime(
            "%Y-%m-%d %H:%M:%S %Z"
        )
        quote_record = (
            "\n\n[MANUAL OUTSTATION QUOTE %d]\n"
            "Amount: INR %s\n"
            "Recorded by: %s\n"
            "Recorded at: %s\n"
            "Notes: %s"
        ) % (
            quote_number,
            format(amount, ",.2f"),
            staff_email or "approved supervisor",
            quoted_at,
            notes or "No quote notes entered.",
        )
        conn.execute(
            "UPDATE inquiries SET details = ?, status = ? WHERE id = ?",
            (details + quote_record, "In Progress", inquiry_id),
        )
        conn.commit()
        return {
            "ok": True,
            "quote_number": quote_number,
            "amount": format(amount, ".2f"),
            "recorded_at": quoted_at,
        }
    except Exception:
        conn.rollback()
        raise
