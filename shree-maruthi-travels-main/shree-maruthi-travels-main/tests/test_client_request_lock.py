"""Pure tests for deterministic booking retry lock keys."""
import sys
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

import operations_client_portal


class ClientRequestLockTests(unittest.TestCase):
    def test_lock_key_is_stable_and_includes_company_and_request_fields(self):
        fields = ["BLR", "2032-01-19", "11:00:00", "Office", "Passenger", None]
        key = operations_client_portal._client_request_lock_key("company-1", fields)
        self.assertEqual(key, operations_client_portal._client_request_lock_key("company-1", fields))
        self.assertNotEqual(key, operations_client_portal._client_request_lock_key("company-2", fields))
        self.assertNotEqual(
            key,
            operations_client_portal._client_request_lock_key("company-1", fields + ["different notes"]),
        )
        self.assertGreaterEqual(key, -(1 << 63))
        self.assertLess(key, 1 << 63)


if __name__ == "__main__":
    unittest.main()
