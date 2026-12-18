import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from api import dte_index, nominas


def make_index(folder, cutoff="2026-12-17"):
    path = Path(folder) / "77309198-6.dte.sqlite"
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE contacts (rut TEXT PRIMARY KEY, dte_email TEXT) WITHOUT ROWID")
    db.execute("CREATE TABLE metadata (company TEXT, cutoff TEXT)")
    db.execute("INSERT INTO contacts VALUES ('97004000-5', 'dte@banco.example')")
    db.execute("INSERT INTO metadata VALUES ('77309198-6', ?)", (cutoff,))
    db.commit()
    db.close()
    return path


class DteIndexTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.config = {"index": str(make_index(self.tmp.name)), "max_age_days": 3}
        self.today = lambda: date(2026, 12, 18)

    def test_returns_current_email(self):
        self.assertEqual(dte_index.lookup("97004000-5", self.config, self.today), "dte@banco.example")
        self.assertIsNone(dte_index.lookup("76000003-5", self.config, self.today))

    def test_stale_or_missing_index_returns_none(self):
        self.assertIsNone(dte_index.lookup("97004000-5", self.config, lambda: date(2026, 12, 25)))
        self.assertIsNone(dte_index.lookup("97004000-5", {"index": self.tmp.name + "/no.sqlite"}))
        self.assertIsNone(dte_index.lookup("97004000-5", {}))
        self.assertIsNone(dte_index.load_config(Path(self.tmp.name) / "absent.json"))

    def test_corrupt_index_returns_none(self):
        bad = Path(self.tmp.name) / "bad.sqlite"
        bad.write_bytes(b"not a database" * 100)
        with patch("sys.stderr"):
            self.assertIsNone(dte_index.lookup("97004000-5", {"index": str(bad)}, self.today))

    def test_index_is_opened_read_only(self):
        dte_index.lookup("97004000-5", self.config, self.today)
        self.assertEqual(sorted(p.name for p in Path(self.tmp.name).iterdir()), ["77309198-6.dte.sqlite"])

    def test_nominas_lookup_adds_dte_email(self):
        item = {"rut": "97004000-5", "business_name": "BANCO", "activities": [], "legal_subtype": None,
                "start_date": None, "ended_date": None, "addresses": []}
        with patch.object(nominas, "manifest", return_value={"version": "v", "shards": 1, "source": "S"}), \
             patch.object(nominas, "shard", return_value={"97004000-5": item}), \
             patch.object(dte_index, "lookup", return_value="dte@banco.example") as found:
            data = nominas.lookup("97004000-5", {"prefix": "nominas/"})
        found.assert_called_once_with("97004000-5")
        self.assertEqual(data["dte_email"], "dte@banco.example")
        self.assertEqual(data["business_name"], "BANCO")


if __name__ == "__main__":
    unittest.main()
