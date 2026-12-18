from datetime import datetime, timedelta, timezone
from unittest import TestCase
from unittest.mock import MagicMock, Mock, patch

from api.cache_flow import CacheUnavailable, SourceUnavailable, resolve


class FlowTest(TestCase):
    def setUp(self):
        self.rut = "99000001-8"
        self.provider = "SII_NOMINAS_PJ"
        self.data = dict(rut=self.rut, source=self.provider, mock=False, data_version="v1")
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        self.valid = dict(self.data, last_sync_at=now, cache_ttl_hours=1, expires_at=None)
        self.old = dict(self.valid, last_sync_at=now - timedelta(days=1))
        self.read = self.enterContext(patch("api.cache_flow.read_taxpayer"))
        self.connect = MagicMock()
        self.cur = self.connect.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
        self.cur.fetchone.return_value = {"acquired": 1, "released": 1}
        self.fetch = Mock(return_value=self.data)
        self.persist = Mock(return_value=True)

    def lookup(self):
        return resolve(self.connect, self.rut, self.provider, self.fetch,
                       self.persist, expected_version="v1")

    def test_hit(self):
        self.read.return_value = self.valid
        self.assertIs(self.lookup(), self.valid)
        self.connect.assert_not_called()
        self.fetch.assert_not_called()

    def test_other_worker_refreshed(self):
        self.read.side_effect = [self.old, self.valid]
        self.assertIs(self.lookup(), self.valid)
        self.fetch.assert_not_called()
        self.assertIn("RELEASE_LOCK", self.cur.execute.call_args.args[0])

    def test_confirm_before_return(self):
        self.read.side_effect = [None, None, self.valid]
        self.assertIs(self.lookup(), self.valid)
        self.persist.assert_called_once_with(self.provider, self.data)

    def test_database_down(self):
        for reads in ([ConnectionError()], [self.old, TimeoutError()]):
            self.read.side_effect = reads
            with self.assertRaises(CacheUnavailable):
                self.lookup()
        self.fetch.assert_not_called()

    def test_lock_busy(self):
        self.read.return_value = None
        self.cur.fetchone.return_value = {"acquired": 0}
        with self.assertRaises(CacheUnavailable):
            self.lookup()
        self.fetch.assert_not_called()
        self.assertEqual(self.cur.execute.call_count, 1)

    def test_source_failure(self):
        for row in (None, self.old):
            self.read.return_value = row
            self.fetch.side_effect = TimeoutError("private")
            with self.assertRaises(SourceUnavailable) as caught:
                self.lookup()
            self.assertEqual(caught.exception.has_history, row is not None)
            self.assertNotIn("private", str(caught.exception))
            self.assertIn("RELEASE_LOCK", self.cur.execute.call_args.args[0])
        self.persist.assert_not_called()

    def test_invalid_response(self):
        self.read.return_value = self.old
        for change in ({"rut": "99000014-K"}, {"mock": True}, {"source": "other"},
                       {"data_version": "v2"}):
            self.fetch.return_value = self.data | change
            with self.assertRaises(SourceUnavailable):
                self.lookup()
        self.persist.assert_not_called()

    def test_absent_is_not_failure(self):
        self.read.return_value = self.old
        self.fetch.return_value = None
        self.assertIsNone(self.lookup())
        self.persist.assert_not_called()

    def test_failed_write_or_stale_readback(self):
        self.read.return_value = self.old
        self.persist.side_effect = [False, ConnectionError(), True]
        for _ in range(3):
            with self.assertRaises(CacheUnavailable):
                self.lookup()
            self.assertIn("RELEASE_LOCK", self.cur.execute.call_args.args[0])

    def test_expired_manifest_cannot_fall_back_to_stale_records(self):
        from api import nominas

        self.read.return_value = self.old
        self.fetch = lambda rut: nominas.lookup(rut, {"prefix": "test/"})
        old_manifest = {"at": 0, "data": {"version": "v1", "shards": 1}}
        with patch.object(nominas, "_manifest", old_manifest), \
                patch.object(nominas.time, "monotonic", return_value=nominas.MANIFEST_TTL + 1), \
                patch.object(nominas, "fetch", side_effect=TimeoutError) as fetch, \
                patch.object(nominas, "shard") as shard:
            with self.assertRaises(SourceUnavailable) as caught:
                self.lookup()
            self.assertTrue(caught.exception.has_history)
            fetch.assert_called_once()
            shard.assert_not_called()
            self.persist.assert_not_called()
            self.assertEqual(old_manifest["at"], 0)

    def test_concurrent_misses_only_fetch_once(self):
        from concurrent.futures import ThreadPoolExecutor
        from contextlib import contextmanager
        from threading import Barrier, Lock

        arrived = Barrier(2, timeout=5)
        mutex = Lock()
        saved = {}

        def read(connect, rut, provider):
            if not saved and not mutex.locked():
                arrived.wait()
                return None
            return saved.get(rut)

        @contextmanager
        def lock(connect, rut):
            with mutex:
                yield

        def persist(provider, data):
            saved[data["rut"]] = self.valid
            return True

        self.read.side_effect = read
        self.persist.side_effect = persist
        with patch("api.cache_flow.refresh_lock", lock), ThreadPoolExecutor(2) as pool:
            jobs = [pool.submit(self.lookup) for _ in range(2)]
            self.assertEqual([job.result(6) for job in jobs], [self.valid, self.valid])
        self.fetch.assert_called_once_with(self.rut)
        self.persist.assert_called_once()
