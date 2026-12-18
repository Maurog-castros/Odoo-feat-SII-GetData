import io
import json
import sys
from datetime import date, datetime, timezone
from unittest import TestCase
from unittest.mock import MagicMock, patch

from api import passenger_wsgi as api, cache_api


class CacheRouteTests(TestCase):
    def setUp(self):
        self.options = {"version": "v1", "ttl_hours": 12, "user": "writer", "password": "fake"}
        config = {"database": "test", "user": "reader", "password": "fake",
                  "taxpayer_cache": self.options}
        self.config = self.enterContext(patch.object(api, "CONFIG"))
        self.config.read_text.return_value = json.dumps(config)
        self.mysql = MagicMock()
        self.enterContext(patch.dict(sys.modules, {"pymysql": self.mysql}))
        self.key = dict(id=1, client_id=2, enabled=True, environment="TEST", valid=True,
                        scopes='["sii:read"]', daily_limit=10, monthly_limit=10)
        self.cursor = self.mysql.connect.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
        self.logs = []

        def execute(sql, args=()):
            if sql.startswith("CALL"):
                self.logs.append(args[:3])
            self.cursor.fetchone.return_value = {
                "acquired": 1, "released": 1, "stamp": datetime(2026, 12, 18),
                "cache_ttl_hours": 12, "monthly": 0, "daily": 0, **self.key,
            }

        self.cursor.execute.side_effect = execute
        self.provider = self.enterContext(patch.object(api.nominas, "lookup"))

    def request(self, rut="99.000.001-8"):
        body = json.dumps({"rut": rut}).encode()
        env = {"REQUEST_METHOD": "POST", "PATH_INFO": api.REAL_ROUTE,
               "HTTP_AUTHORIZATION": "Bearer " + "x" * 48,
               "wsgi.input": io.BytesIO(body), "CONTENT_LENGTH": str(len(body))}
        status = []
        response = api.application(env, lambda line, headers: status.append(int(line[:3])))
        return status[0], json.loads(b"".join(response))

    def enable_audit(self):
        config = json.loads(self.config.read_text.return_value)
        config["query_audit"] = True
        self.config.read_text.return_value = json.dumps(config)

    def audit_calls(self):
        return [call.args[1] for call in self.cursor.execute.call_args_list
                if call.args[0].startswith("CALL api_log_lookup")]

    def test_access_only_without_valid_lookup(self):
        self.enable_audit()
        self.assertEqual(self.request("99000001-9")[0], 400)
        self.key["scopes"] = '["mock:read"]'
        self.assertEqual(self.request()[0], 403)
        self.assertEqual(self.audit_calls(), [])
        self.assertEqual(self.logs, [(1, api.REAL_ROUTE, 400), (1, api.REAL_ROUTE, 403)])

    def test_lookup_audit_not_found_and_source_error(self):
        self.enable_audit()
        self.provider.side_effect = [None, OSError()]
        with patch("api.cache_flow.read_taxpayer", return_value=None):
            self.assertEqual(self.request()[0], 404)
            self.assertEqual(self.request()[0], 503)
        self.assertEqual([(args[1], *args[-2:]) for args in self.audit_calls()],
                         [(404, "99000001-8", "API"), (503, "99000001-8", "API")])

    def test_permission_first(self):
        self.key["scopes"] = '["mock:read"]'
        self.assertEqual(self.request()[0], 403)
        self.assertEqual(self.mysql.connect.call_count, 1)
        self.provider.assert_not_called()

    def test_invalid_config_does_not_bypass_cache(self):
        self.config.read_text.return_value = json.dumps(
            dict(database="test", user="reader", password="fake", taxpayer_cache={}))
        self.assertEqual(self.request()[0], 503)
        self.provider.assert_not_called()

    def test_database_down(self):
        self.mysql.connect.side_effect = [self.mysql.connect.return_value, ConnectionError()]
        self.assertEqual(self.request()[0], 503)
        self.provider.assert_not_called()
        self.assertEqual(self.logs, [(1, api.REAL_ROUTE, 503)])

    def test_disabled_provider(self):
        from api import cache_flow
        self.key["cache_ttl_hours"] = 0
        with patch.object(cache_flow, "read_taxpayer", return_value=None):
            self.assertEqual(self.request()[0], 503)
        self.provider.assert_not_called()

    def test_history_warning(self):
        with patch.object(cache_api, "resolve", side_effect=cache_api.SourceUnavailable(True)):
            status, data = self.request()
        self.assertEqual(status, 503)
        self.assertEqual(set(data), {"error", "has_history"})
        self.assertTrue(data["has_history"])

    def test_load_then_hit(self):
        self.enable_audit()
        from api import cache_flow
        stored = dict(rut="99000001-8", business_name="Demo", taxpayer_type="01",
                      data_version="v1", last_sync_at=datetime.now(timezone.utc).replace(tzinfo=None), expires_at=None,
                      cache_ttl_hours=1, start_date=date(2020, 1, 1), termination_date=None,
                      dte_email="private@example.invalid", addresses=[], activities=[
                          dict(code=code, description=code, start_date=None) for code in ("01", "02")])
        self.provider.return_value = dict(mock=False, rut=stored["rut"],
                                          source=cache_api.PROVIDER, data_version="v1")
        with patch.object(cache_flow, "read_taxpayer", side_effect=[None, None, stored, stored]), \
                patch.object(cache_api, "save_taxpayer", return_value=True) as save:
            first = self.request()
            self.assertEqual(first, self.request())
        self.assertEqual(first[0], 200)
        self.assertEqual(first[1]["start_date"], "2020-01-01")
        self.assertIsNone(first[1]["dte_email"])
        self.assertIsNone(first[1]["business_activity"])
        self.assertTrue(first[1]["activity_choice_required"])
        self.assertNotIn("last_sync_at", first[1])
        self.provider.assert_called_once_with(stored["rut"])
        save.assert_called_once()
        self.assertEqual([(args[1], *args[-2:]) for args in self.audit_calls()],
                         [(200, "99000001-8", "API"), (200, "99000001-8", "CACHE")])
