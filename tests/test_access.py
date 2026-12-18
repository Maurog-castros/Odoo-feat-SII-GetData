import unittest
from datetime import datetime
from unittest.mock import Mock, patch

from api import access


class AccessTests(unittest.TestCase):
    def test_old_header_and_invalid_bearer(self):
        for auth in ("", "Basic abc", "Bearer short"):
            cursor = Mock()
            cursor.fetchone.return_value = {"stamp": datetime.now()}
            status, _ = access.serve(cursor, {"HTTP_AUTHORIZATION": auth,
                                             "HTTP_X_MOCK_KEY": "old"}, [], None)
            self.assertTrue(status.startswith("401"))

    def test_permissions(self):
        key = dict(scopes='["mock:read"]', enabled=True, environment="DEV")
        self.assertTrue(access.allowed(key))
        for change in (dict(scopes='["taxpayers:read"]'), dict(enabled=False),
                       dict(environment="PROD")):
            self.assertFalse(access.allowed(key | change))

    def test_quotas(self):
        cursor = Mock()
        key = dict(client_id=1, daily_limit=3, monthly_limit=10)
        for day, month, result in [(2, 9, False), (3, 9, True), (1, 10, True)]:
            cursor.fetchone.return_value = dict(daily=day, monthly=month)
            self.assertEqual(access.exhausted(cursor, key, datetime.now()), result)

    @patch("api.access.identify")
    def test_revoked_while_waiting(self, identify):
        key = dict(id=3, client_id=1, enabled=True, valid=True,
                   scopes='["mock:read"]', environment="DEV")
        identify.side_effect = [key, key | {"valid": False}]
        cursor = Mock()
        cursor.fetchone.side_effect = [{"acquired": 1}, {"stamp": datetime.now()}]
        status, _ = access.serve(cursor, {}, [], None)
        self.assertTrue(status.startswith("401"))
        self.assertIn("RELEASE_LOCK", cursor.execute.call_args.args[0])
