"""Pure ETS input validation tests; no database or external services."""
import sys
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

import operations_ets


class EtsNumericValidationTests(unittest.TestCase):
    def test_non_finite_money_is_rejected(self):
        for value in ("NaN", "Infinity", "-Infinity"):
            with self.subTest(value=value):
                self.assertIs(operations_ets._money(value), False)

    def test_non_finite_numbers_are_not_serialized(self):
        for value in ("NaN", "Infinity", "-Infinity"):
            with self.subTest(value=value):
                self.assertIsNone(operations_ets._num(value))

    def test_contract_contribution_is_package_less_driver_pay(self):
        self.assertEqual(operations_ets._contract_contribution("125000", "78000"), 47000.0)
        self.assertEqual(operations_ets._contract_contribution(None, None), 0.0)


if __name__ == "__main__":
    unittest.main()
