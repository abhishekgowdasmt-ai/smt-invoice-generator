import sys
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock, patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
import operations_ets_month as month


class MonthlyTermsTests(unittest.TestCase):
    start, end = date(2028, 2, 1), date(2028, 2, 29)

    def amounts(self, begin=None, finish=None, status="active", entry=None):
        return month.monthly_amounts(self.start, self.end, begin or self.start, finish, status, 70000, 20000, entry)

    def test_calendar_months(self):
        self.assertEqual(month.month_dates("2028-02"), (self.start, self.end))
        for raw in ("2028-2", "2028-13", None, "0000-01"):
            self.assertIsNone(month.month_dates(raw))

    def test_full_month_uses_agreed_amounts(self):
        self.assertEqual(self.amounts(finish=self.end), ("Monthly terms", 70000, 20000))

    def test_partial_month_needs_both_staff_amounts(self):
        for begin, finish in [(date(2028, 2, 2), None), (self.start, date(2028, 2, 28))]:
            self.assertEqual(self.amounts(begin, finish), ("Partial month", None, None))
            self.assertEqual(self.amounts(begin, finish, entry=(10000, 0)), ("Staff entry", 10000, 0))

    def test_unknown_ended_or_paused_periods_need_review(self):
        for status in ("ended", "paused"):
            self.assertEqual(self.amounts(status=status), ("Needs review", None, None))

    def test_amounts_are_exact_paise_within_storage_range(self):
        self.assertEqual(month._amount("12345.60"), Decimal("12345.60"))
        for raw in ("0.001", "NaN", "1e200", -1, None):
            self.assertIsNone(month._amount(raw))


class MonthlyEntryTests(unittest.TestCase):
    def setUp(self):
        self.cid, self.sid, self.actor = (str(uuid4()) for _ in range(3))
        self.cur = Mock()
        self.contract = ("BLR", "Example", date(2026, 11, 15), None)
        self.cost = (Decimal("250.00"), date(2026, 11, 17), "BLR", None)

    def save(self, rows, **fields):
        self.cur.fetchone.side_effect = rows
        with patch.object(month.pg, "_actor_work", side_effect=lambda _, work: work(self.cur)):
            return month.save(self.actor, self.cid, "2026-11", {"reason": "Receipt reviewed", **fields})

    def test_missing_schema_returns_before_any_write(self):
        result = self.save([(False,)], kind="terms", revenue=12000, driver_pay=7000)
        self.assertEqual(result["error"], "unavailable")
        self.assertEqual(self.cur.execute.call_count, 1)

    def test_partial_month_saves_explicit_amounts_and_reason(self):
        self.assertTrue(self.save([(True,), self.contract], kind="terms", revenue="900.00", driver_pay=0)["ok"])
        args = self.cur.execute.call_args_list[-2].args[1]
        self.assertEqual(args, (self.cid, date(2026, 11, 1), Decimal(900), Decimal(0), "Receipt reviewed"))
        self.assertIn("audit_logs", self.cur.execute.call_args.args[0])

    def test_shared_receipt_remainder_can_be_allocated(self):
        self.assertTrue(self.save([(True,), self.contract, self.cost, (Decimal(150),)],
                                  kind="maintenance", source_id=self.sid, amount="100")["ok"])
        self.assertEqual(self.cur.execute.call_args_list[-2].args[1], (self.cid, self.sid, Decimal(100)))

    def test_shared_receipt_cannot_be_overallocated(self):
        result = self.save([(True,), self.contract, self.cost, (Decimal(150),)],
                           kind="maintenance", source_id=self.sid, amount="100.01")
        self.assertEqual(result["error"], "invalid")
        self.assertFalse(any("INSERT INTO" in call.args[0] for call in self.cur.execute.call_args_list))

    def test_different_company_expense_is_rejected(self):
        other_company = (*self.cost[:3], "Other")
        self.assertFalse(self.save([(True,), self.contract, other_company],
                                   kind="expense", source_id=self.sid, amount=1)["ok"])
