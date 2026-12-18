from datetime import date, datetime
import sqlite3
import unittest
from api.site_audit import filters, report, render, local_time, utc_start
from scripts.deploy import pending
from unittest.mock import patch


class Cursor:
    def __init__(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
        CREATE TABLE api_request_logs(id,client_id,created_at,endpoint,http_status,duration_ms);
        CREATE TABLE taxpayer_queries(request_id,source);
        INSERT INTO api_request_logs VALUES
        (1,1,'2026-12-17 23:59:00','/lookup',200,20),
        (2,2,'2026-12-17 23:59:00','/lookup',429,5),
        (3,1,'2026-12-18 00:00:00','/lookup',404,10),
        (4,NULL,'2026-12-17 00:00:00','/lookup',401,1);
        INSERT INTO taxpayer_queries VALUES (1,'CACHE'),(3,'API');
        """)

    def execute(self, sql, args):
        self.rows = self.db.execute(sql.replace("%s", "?"), [str(a) if isinstance(a,date) else a for a in args])

    def fetchall(self):
        rows = [dict(r) for r in self.rows]
        for row in rows:
            if "created_at" in row:
                row["created_at"] = datetime.fromisoformat(row["created_at"])
        return rows


class AuditTests(unittest.TestCase):
    def test_santiago_clock(self):
        self.assertEqual(local_time(datetime(2026,12,18,9,56,49)).isoformat(),
                         "2026-12-18T06:56:49-03:00")
        self.assertEqual(utc_start(date(2026,7,1)), datetime(2026,7,1,4))
        self.assertEqual(utc_start(date(2026,12,1)), datetime(2026,12,1,3))

    def test_filters(self):
        for query in ["site=0+OR+1", "result=201", "from=2025-01-01", "to=2027-02-01"]:
            with self.assertRaises(ValueError):
                filters(query, date(2026,12,18))

    def test_site_and_dates(self):
        cur = Cursor()
        self.addCleanup(cur.db.close)
        selection = filters("to=2026-12-17&site=1", date(2026,12,18))
        totals, events = report(cur, selection)
        self.assertEqual(len(events), 2)
        self.assertEqual(totals[0]["external"], 1)
        self.assertEqual(totals[0]["cached"], 1)
        page = render([dict(id=1,name="<script>",environment="DEV")], selection, totals, events, {})
        self.assertNotIn("<script>", page)
        self.assertIn("17/12/2026 21:00:00", page)
        for query, status in [("site=2",429),("site=0&result=denied",401),("result=404",404)]:
            rows = report(cur, filters(query,date(2026,12,18)))[1]
            self.assertEqual([r["http_status"] for r in rows],[status])

    @patch("scripts.deploy.subprocess.run")
    def test_remote_drift(self, run):
        run.return_value.returncode = 0
        run.return_value.stdout = b"previous"
        class Remote:
            def retrbinary(self, cmd, write):
                write(b"a"*40 if cmd.endswith(".txt") else b"edited")
        with self.assertRaises(RuntimeError):
            pending(Remote(), {"admin.py"}, {"admin.py":b"new"})
