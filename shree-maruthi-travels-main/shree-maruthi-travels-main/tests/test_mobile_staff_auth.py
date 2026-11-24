"""SMT Mobile supervisor auth and cross-role isolation tests.

Uses disposable *_test only when a database URL is configured.
Never targets smt_dev or production writes.
"""
import os
import sys
import unittest
import uuid
from pathlib import Path

from dotenv import load_dotenv

APP_ROOT = Path(__file__).resolve().parents[1]
BACKEND = APP_ROOT / "backend"
for key in ("STAFF_TOKEN", "RAC_JWT_SECRET", "SMT_DEV_DATABASE_URL", "SMT_DEV_BOOTSTRAP_OWNER_ID"):
    os.environ.pop(key, None)
load_dotenv(APP_ROOT / ".env")


def _prefer_disposable_database():
    flag = (os.environ.get("SMT_REVISION8_DISPOSABLE") or "").strip().lower()
    if flag not in ("1", "yes", "true"):
        return
    override = (os.environ.get("SMT_REVISION8_DATABASE_URL") or "").strip().strip("\"'")
    if override:
        os.environ["SMT_DEV_DATABASE_URL"] = override
    owner = (os.environ.get("SMT_REVISION8_BOOTSTRAP_OWNER_ID") or "").strip().strip("\"'")
    if owner:
        os.environ["SMT_DEV_BOOTSTRAP_OWNER_ID"] = owner


_prefer_disposable_database()
os.environ["SMT_MOBILE_LOCAL_LOGIN"] = "yes"
sys.path.insert(0, str(APP_ROOT))
sys.path.insert(0, str(BACKEND))

import backend.app as app_module
import staff_auth
import driver_auth
import dev_postgres

OWNER = "abhishekgowdasmt@gmail.com"
_LOCAL_SERVER_ADDRESSES = (None, "127.0.0.1", "127.0.0.1/32", "::1", "::1/128")


def require_disposable_local_database():
    flag = (os.environ.get("SMT_REVISION8_DISPOSABLE") or "").strip().lower()
    if flag not in ("1", "yes", "true"):
        raise unittest.SkipTest(
            "Set SMT_REVISION8_DISPOSABLE=yes only for a disposable local database"
        )
    dsn = dev_postgres.local_development_dsn()
    if dsn is None:
        raise unittest.SkipTest("refusing to run without a local database URL")
    import psycopg
    with psycopg.connect(dsn, connect_timeout=5) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT current_database(), inet_server_addr()::text")
            name, address = cur.fetchone()
    folded = (name or "").lower()
    if folded in ("smt_dev", "postgres", "template0", "template1") or "prod" in folded:
        raise unittest.SkipTest("refusing database " + name)
    if not folded.endswith("_test"):
        raise unittest.SkipTest("the disposable database name must end with _test")
    if address not in _LOCAL_SERVER_ADDRESSES:
        raise unittest.SkipTest("refusing a database server that is not on this machine")
    return name


class MobileStaffAuthTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.database_name = require_disposable_local_database()
        cls.owner_identity = dev_postgres.resolve_login_identity(OWNER)

    def test_01_login_options_public(self):
        client = app_module.app.test_client()
        options = client.get("/api/admin/mobile/login-options")
        self.assertEqual(options.status_code, 200, options.get_json())
        body = options.get_json()
        self.assertTrue(body.get("success"))
        self.assertIn("google_login", body)
        self.assertIn("local_login", body)
        if body.get("local_login"):
            self.assertIn(OWNER, body.get("local_staff") or [])

    def test_02_local_login_allowlist_and_session(self):
        if not self.owner_identity.get("ok"):
            raise unittest.SkipTest(
                "Owner identity is not seeded on "
                + self.database_name
                + "; apply staff identity seed before full supervisor session tests"
            )
        client = app_module.app.test_client()
        denied = client.post("/api/admin/mobile/local-login", json={
            "email": "not-on-allowlist@example.com",
        })
        self.assertEqual(denied.status_code, 403)

        login = client.post("/api/admin/mobile/local-login", json={"email": OWNER})
        self.assertEqual(login.status_code, 200, login.get_json())
        token = login.get_json().get("token")
        self.assertTrue(token)
        self.assertEqual(login.get_json().get("mode"), "supervisor")

        me = client.get(
            "/api/admin/me",
            headers={"Authorization": "Bearer " + token},
        )
        self.assertEqual(me.status_code, 200, me.get_json())
        self.assertTrue(me.get_json().get("authenticated"))
        self.assertEqual(me.get_json().get("email"), OWNER)

    def test_03_driver_token_cannot_use_supervisor_apis(self):
        fake_driver = driver_auth.issue_token(str(uuid.uuid4()), str(uuid.uuid4()))
        self.assertTrue(fake_driver)
        client = app_module.app.test_client()
        me = client.get(
            "/api/admin/me",
            headers={"Authorization": "Bearer " + fake_driver},
        )
        self.assertEqual(me.status_code, 401)

    def test_04_staff_token_cannot_use_driver_apis(self):
        token = staff_auth.issue_token(OWNER)
        self.assertTrue(token)
        client = app_module.app.test_client()
        profile = client.get(
            "/api/driver/profile",
            headers={"Authorization": "Bearer " + token},
        )
        self.assertEqual(profile.status_code, 401)


if __name__ == "__main__":
    unittest.main()
