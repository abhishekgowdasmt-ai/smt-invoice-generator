"""Unit tests for staff-recorded quotes on the existing SQLite inquiry log."""
import sqlite3
import sys
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

import outstation_quotes


class ManualOutstationQuoteTests(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.execute(
            "CREATE TABLE inquiries (id INTEGER PRIMARY KEY, service_type TEXT, details TEXT, status TEXT)"
        )
        self.conn.execute(
            "INSERT INTO inquiries VALUES (1, 'Outstation', 'Pickup: Bengaluru', 'Pending')"
        )
        self.conn.execute(
            "INSERT INTO inquiries VALUES (2, 'Airport Transfer', 'Airport pickup', 'Pending')"
        )
        self.conn.commit()
        self.now = datetime(2026, 11, 26, 10, 30, tzinfo=ZoneInfo("Asia/Kolkata"))

    def tearDown(self):
        self.conn.close()

    def test_quote_is_recorded_with_amount_staff_and_timestamp(self):
        result = outstation_quotes.record_manual_quote(
            self.conn, 1, "12500", "Includes tolls\nValid for 24 hours", "staff@example.com", self.now
        )
        row = self.conn.execute("SELECT details, status FROM inquiries WHERE id = 1").fetchone()
        self.assertTrue(result["ok"])
        self.assertEqual(result["amount"], "12500.00")
        self.assertEqual(row[1], "In Progress")
        self.assertIn("Amount: INR 12,500.00", row[0])
        self.assertIn("Recorded by: staff@example.com", row[0])
        self.assertIn("2026-11-26 10:30:00 IST", row[0])
        self.assertIn("Notes: Includes tolls Valid for 24 hours", row[0])

    def test_quote_revisions_append_without_erasing_history(self):
        first = outstation_quotes.record_manual_quote(self.conn, 1, "10000", "First", "staff", self.now)
        second = outstation_quotes.record_manual_quote(self.conn, 1, "11000", "Revised", "staff", self.now)
        details = self.conn.execute("SELECT details FROM inquiries WHERE id = 1").fetchone()[0]
        self.assertEqual(first["quote_number"], 1)
        self.assertEqual(second["quote_number"], 2)
        self.assertIn("Amount: INR 10,000.00", details)
        self.assertIn("Amount: INR 11,000.00", details)

    def test_invalid_amount_and_non_outstation_request_do_not_write(self):
        invalid = outstation_quotes.record_manual_quote(self.conn, 1, "NaN", "", "staff", self.now)
        wrong_service = outstation_quotes.record_manual_quote(self.conn, 2, "5000", "", "staff", self.now)
        details, status = self.conn.execute("SELECT details, status FROM inquiries WHERE id = 1").fetchone()
        self.assertFalse(invalid["ok"])
        self.assertFalse(wrong_service["ok"])
        self.assertEqual(details, "Pickup: Bengaluru")
        self.assertEqual(status, "Pending")


if __name__ == "__main__":
    unittest.main()
