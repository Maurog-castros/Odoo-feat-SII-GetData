from datetime import datetime, timedelta
from unittest import TestCase
from unittest.mock import MagicMock

from api.taxpayer_cache import is_fresh, read_taxpayer


class FreshnessTest(TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 18, 4)
        self.row = dict(last_sync_at=self.now - timedelta(hours=1), expires_at=None,
                        cache_ttl_hours=None, data_version="v1")

    def test_missing_and_default(self):
        self.assertFalse(is_fresh(self.row, self.now))
        self.assertTrue(is_fresh(self.row, self.now, default_hours=2))
        self.assertFalse(is_fresh(self.row, self.now, default_hours=1))

    def test_first_limit_wins_and_zero_disables(self):
        self.row["expires_at"] = self.now + timedelta(seconds=1)
        self.assertTrue(is_fresh(self.row, self.now))
        for hours in (0, 1):
            self.row["cache_ttl_hours"] = hours
            self.assertFalse(is_fresh(self.row, self.now, default_hours=12))
        self.row.update(cache_ttl_hours=2, expires_at=self.now)
        self.assertFalse(is_fresh(self.row, self.now))

    def test_read_does_not_renew(self):
        self.row["cache_ttl_hours"] = 2
        before = self.row.copy()
        self.assertTrue(is_fresh(self.row, self.now, expected_version="v1"))
        self.assertFalse(is_fresh(self.row, self.now, expected_version="v2"))
        self.assertFalse(is_fresh(self.row, self.now + timedelta(hours=1)))
        self.assertEqual(before, self.row)

    def test_unusable_dates(self):
        for stamp in (None, self.now + timedelta(seconds=1)):
            self.row["last_sync_at"] = stamp
            self.assertFalse(is_fresh(self.row, self.now, default_hours=2))


class ReaderTest(TestCase):
    def setUp(self):
        self.connect = MagicMock()
        self.connection = self.connect.return_value
        self.cursor = self.connection.__enter__.return_value.cursor.return_value
        self.cur = self.cursor.__enter__.return_value
        self.args = self.connect, "99000001-8", "SII_NOMINAS"

    def assert_closed(self):
        self.cursor.__exit__.assert_called_once()
        self.connection.__exit__.assert_called_once()

    def test_missing(self):
        self.cur.fetchone.return_value = None
        self.assertIsNone(read_taxpayer(*self.args))
        self.cur.fetchall.assert_not_called()
        self.assert_closed()

    def test_disconnect(self):
        self.cur.fetchone.return_value = {}
        self.cur.fetchall.side_effect = ConnectionError
        with self.assertRaises(ConnectionError):
            read_taxpayer(*self.args)
        self.assert_closed()

    def test_connection_failure(self):
        self.connect.side_effect = TimeoutError
        with self.assertRaises(TimeoutError):
            read_taxpayer(*self.args)

    def test_mock_requires_explicit_mode(self):
        with self.assertRaises(ValueError):
            read_taxpayer(self.connect, "99000001-8", "SII_MOCK_V1")
        self.connect.assert_not_called()

    def test_parameterized_and_complete(self):
        self.cur.fetchone.return_value = {"last_sync_at": datetime(2026, 1, 1)}
        self.cur.fetchall.side_effect = [[{"city": "Demo"}], [{"code": "01"}]]
        result = read_taxpayer(*self.args)
        self.assertEqual(result["addresses"][0]["city"], "Demo")
        self.assertEqual(result["activities"][0]["code"], "01")
        for call in self.cur.execute.call_args_list[1:]:
            sql, params = call.args
            self.assertNotIn(self.args[1], sql)
            self.assertEqual(params[0], self.args[1])
        self.assert_closed()
