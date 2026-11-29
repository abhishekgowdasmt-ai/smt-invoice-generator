"""Pure unit tests for the GPS payout gate and payout SLA clock."""
import sys
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path
from unittest.mock import Mock, patch
from uuid import uuid4

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

import operations_finance
import operations_gps


class GpsPayoutQualityTests(unittest.TestCase):
    def setUp(self):
        self.points = [
            {
                "latitude": 12.9000,
                "longitude": 77.6000,
                "accuracy_m": 12,
                "recorded_at": "2026-11-25T04:00:00Z",
            },
            {
                "latitude": 12.9100,
                "longitude": 77.6000,
                "accuracy_m": 14,
                "recorded_at": "2026-11-25T04:05:00Z",
            },
        ]

    def test_good_trail_is_quoteable_from_gps_distance(self):
        result = operations_gps.assess_gps_trail(self.points)
        self.assertEqual(result["quality_status"], "good")
        self.assertGreater(result["gps_km"], 1.0)
        self.assertEqual(result["quality_issues"], [])

    def test_missing_or_single_point_trail_is_not_quoteable(self):
        self.assertEqual(operations_gps.assess_gps_trail([])["quality_status"], "missing")
        one_point = operations_gps.assess_gps_trail(self.points[:1])
        self.assertEqual(one_point["quality_status"], "low_quality")
        self.assertTrue(any("2 GPS points" in issue for issue in one_point["quality_issues"]))

    def test_poor_accuracy_long_gap_and_implausible_speed_block_quote(self):
        poor_accuracy = [dict(point) for point in self.points]
        poor_accuracy[0]["accuracy_m"] = 101
        self.assertEqual(operations_gps.assess_gps_trail(poor_accuracy)["quality_status"], "low_quality")

        long_gap = [dict(point) for point in self.points]
        long_gap[1]["recorded_at"] = "2026-11-25T04:16:00Z"
        self.assertTrue(any("15 minutes" in issue for issue in operations_gps.assess_gps_trail(long_gap)["quality_issues"]))

        impossible = [dict(point) for point in self.points]
        impossible[1]["latitude"] = 13.0
        impossible[1]["recorded_at"] = "2026-11-25T04:01:00Z"
        self.assertTrue(any("160 km/h" in issue for issue in operations_gps.assess_gps_trail(impossible)["quality_issues"]))

    def test_buffered_samples_must_belong_to_the_active_trip_window(self):
        started = datetime(2026, 11, 25, 4, 0, tzinfo=timezone.utc)
        now = datetime(2026, 11, 25, 5, 0, tzinfo=timezone.utc)
        self.assertIsNone(
            operations_gps.gps_timestamp_issue(
                "2026-11-25T03:59:00Z", started, now=now
            )
        )
        self.assertIn(
            "before the active trip",
            operations_gps.gps_timestamp_issue(
                "2026-11-25T03:57:00Z", started, now=now
            ),
        )
        self.assertIn(
            "future",
            operations_gps.gps_timestamp_issue(
                "2026-11-25T05:06:00Z", started, now=now
            ),
        )

    def test_short_trail_in_middle_of_long_trip_requires_review(self):
        start = "2026-11-25T03:00:00Z"
        end = "2026-11-25T05:00:00Z"
        result = operations_gps.assess_gps_trail(self.points, started_at=start, ended_at=end)
        self.assertEqual(result["quality_status"], "low_quality")
        self.assertEqual(len(result["quality_issues"]), 2)
        self.assertGreater(result["gps_km"], 0)

    def test_full_session_coverage_at_the_existing_gap_limit(self):
        result = operations_gps.assess_gps_trail(
            self.points, started_at="2026-11-25T03:45:00Z", ended_at="2026-11-25T04:20:00Z"
        )
        self.assertEqual(result["quality_status"], "good")


class PayoutSlaClockTests(unittest.TestCase):
    def test_one_second_late_is_overdue_before_display_rounding(self):
        now = datetime.now(timezone.utc)
        _, remaining = operations_finance._payout_sla_timing(now - timedelta(hours=48, seconds=1), now)
        self.assertLess(remaining, 0)

    def test_deadline_is_48_elapsed_hours_from_utc_completion(self):
        completed = datetime(2026, 11, 25, 9, 0, tzinfo=timezone(timedelta(hours=5, minutes=30)))
        now = datetime(2026, 11, 27, 3, 30, tzinfo=timezone.utc)
        deadline, hours_left = operations_finance._payout_sla_timing(completed, now)
        self.assertEqual(deadline, datetime(2026, 11, 27, 3, 30, tzinfo=timezone.utc))
        self.assertEqual(hours_left, 0)
        self.assertEqual(operations_finance._iso_utc(deadline), "2026-11-27T03:30:00Z")

    def test_missing_completion_has_no_deadline(self):
        self.assertEqual(
            operations_finance._payout_sla_timing(None, datetime.now(timezone.utc)),
            (None, None),
        )


class PayoutCreationTests(unittest.TestCase):
    def setUp(self):
        self.booking, self.driver, self.staff = (str(uuid4()) for _ in range(3))
        self.cur = Mock()
        self.duty = (self.booking, str(uuid4()), "completed", self.driver)
        self.cur.fetchone.side_effect = [(*self.duty, "Airport"), None]
        self.audit = Mock()
        finance = operations_finance
        patches = [
            patch.object(finance.pg, "_actor_work", side_effect=lambda _, work: work(self.cur)),
            patch.object(finance, "_can_branch", return_value=True),
            patch.object(finance, "_schema_or_unavailable", return_value=None),
            patch.object(finance, "_select_payout", return_value={}),
            patch.object(finance, "_audit", self.audit),
        ]
        for item in patches:
            item.start()
            self.addCleanup(item.stop)

    def create(self, quality="good", **fields):
        gps = {"quality_status": quality, "gps_km": 12.5, "quality_issues": ["Incomplete GPS"]}
        with patch.object(operations_gps, "summarize_booking_gps", return_value=gps):
            return operations_finance.create_payout(self.staff, {"booking_id": self.booking, **fields})

    def test_rate_saves_assigned_driver_and_server_total_without_client_amount(self):
        self.assertTrue(self.create(rate_mode="km", rate="4.20")["ok"])
        args = next(call.args[1] for call in self.cur.execute.call_args_list
                    if "INSERT INTO driver_payouts" in call.args[0])
        self.assertEqual(args[2], self.driver)
        self.assertEqual(str(args[4]), "52.50")
        self.assertIn("GPS rate 4.20", self.audit.call_args.args[-1])

    def test_conflicting_driver_is_rejected(self):
        self.assertFalse(self.create(driver_id=str(uuid4()), amount=100, notes="reviewed")["ok"])
        self.audit.assert_not_called()

    def test_bad_gps_blocks_rate_even_with_amount_and_notes(self):
        result = self.create("low_quality", rate_mode="km", rate=4, amount=5, notes="reviewed")
        self.assertEqual(result["error"], "gps_quality")
        self.audit.assert_not_called()

    def test_missing_gps_requires_a_manual_reason(self):
        self.assertEqual(self.create("missing", amount=100)["error"], "manual_reason_required")

    def test_manual_reason_is_preserved_in_audit(self):
        self.assertTrue(self.create("missing", amount=100, notes="Approved dispatch record")["ok"])
        self.assertIn("Approved dispatch record", self.audit.call_args.args[-1])

    def test_invalid_decimal_input_is_rejected(self):
        for value in ("NaN", "Infinity", "1e200"):
            self.assertIs(operations_finance._money(value), False)

    def test_round_trip_labels_are_recognized_without_matching_unrelated_duties(self):
        for label in ("Round Trip", "outstation round-trip", "AIRPORT ROUNDTRIP", "two_way", "Return trip", "to & fro"):
            with self.subTest(label=label):
                self.assertTrue(operations_finance.is_round_trip(label))
        for label in (None, "", "One way", "Airport drop", "Playground trip", "Airport"):
            self.assertFalse(operations_finance.is_round_trip(label))

    def test_round_trip_server_blocks_hour_and_km_quotes_and_rate_creation(self):
        for mode in ("km", "hours"):
            self.cur.fetchone.side_effect = [(self.booking, "completed", self.duty[1], 3, "Round Trip")]
            quote = operations_finance.quote_payout_from_rate(
                self.staff, {"booking_id": self.booking, "rate_mode": mode, "rate": 5})
            self.assertEqual(quote["error"], "round_trip_review")
            self.cur.fetchone.side_effect = [(*self.duty, "Round Trip"), None]
            result = self.create(rate_mode=mode, rate=5, amount=10, notes="Reviewed", round_trip_reviewed=True)
            self.assertEqual(result["error"], "round_trip_review")
        self.audit.assert_not_called()

    def test_round_trip_requires_review_and_records_amount_reason_and_reviewer(self):
        for fields in ({"amount": 25, "notes": "Reason"}, {"amount": 25, "round_trip_reviewed": True}):
            self.cur.fetchone.side_effect = [(*self.duty, "Round Trip"), None]
            self.assertEqual(self.create(**fields)["error"], "round_trip_review")
        self.cur.fetchone.side_effect = [(*self.duty, "Round Trip"), None]
        self.assertTrue(self.create("missing", amount=25, notes="Trail missing, reviewed duty slip",
                                    round_trip_reviewed=True)["ok"])
        audit = self.audit.call_args.args
        self.assertEqual((audit[1], audit[3]), (self.staff, "payout.round_trip_review"))
        self.assertIn("25.00", audit[-1])
        self.assertIn("reviewed duty slip", audit[-1])

    def test_pending_round_trip_needs_manual_review_before_payment(self):
        pending = (self.booking, self.duty[1], "pending", self.booking, 100, "Old notes", "Round Trip")
        def update(already_reviewed, **fields):
            self.cur.fetchone.side_effect = [(*pending, already_reviewed)]
            return operations_finance.update_payout(self.staff, self.booking, fields)
        self.assertEqual(update(False, status="paid")["error"], "round_trip_review")
        self.assertEqual(update(True, notes="")["error"], "round_trip_review")
        self.assertEqual(update(True, amount=50, notes="Adjustment")["error"], "round_trip_review")
        self.assertTrue(update(False, amount=50, notes="Trail and dispatch slip reviewed",
                               round_trip_reviewed=True)["ok"])
        self.assertTrue(update(True, status="paid")["ok"])
        self.assertTrue(update(False, status="cancelled")["ok"])


if __name__ == "__main__":
    unittest.main()
