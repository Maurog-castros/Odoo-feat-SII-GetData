"""Contrato del escritor. exercise_mariadb requiere una sesión de pruebas exclusiva."""

from contextlib import nullcontext
import re
from unittest import TestCase
from unittest.mock import MagicMock, patch
from uuid import uuid4

from api.cache_writer import save_taxpayer
from api.taxpayer_cache import read_taxpayer

PROVIDER = "SII_NOMINAS_PJ"
RUT = "99000001-8"
SAMPLE = dict(mock=False, rut=RUT, source=PROVIDER, data_version="v1",
              business_name="Demo", dte_email="demo@example.invalid",
              addresses=[{"full_address": "Calle de prueba"}],
              activities=[{"code": "01", "description": "Software"}])


class WriterTests(TestCase):
    def setUp(self):
        self.connect = MagicMock()
        self.db = self.connect.return_value.__enter__.return_value
        self.cur = self.db.cursor.return_value.__enter__.return_value
        self.cur.fetchone.side_effect = [{"id": 1}, {"provider_id": 1, "status": None}]

    def test_bad_identity(self):
        for change in (dict(mock=True), dict(rut="99000001-9"), dict(source="SII_MOCK_V1"),
                       dict(data_version=""), dict(activities=[{}]), dict(activities=SAMPLE["activities"] * 2)):
            with self.assertRaises(ValueError):
                save_taxpayer(self.connect, PROVIDER, SAMPLE | change)
        self.connect.assert_not_called()

    def test_collision(self):
        self.cur.fetchone.side_effect = [{"id": 1}, {"provider_id": 2, "status": "MOCK"}]
        with self.assertRaises(ValueError):
            save_taxpayer(self.connect, PROVIDER, SAMPLE)
        self.db.rollback.assert_called_once()
        self.db.commit.assert_not_called()

    def test_commit(self):
        self.assertTrue(save_taxpayer(self.connect, PROVIDER, SAMPLE))
        self.db.commit.assert_called_once()
        self.db.rollback.assert_not_called()

    def test_failed_commit(self):
        self.db.commit.side_effect = ConnectionError
        with self.assertRaises(ConnectionError):
            save_taxpayer(self.connect, PROVIDER, SAMPLE)
        self.db.rollback.assert_called_once()


def exercise_mariadb(db):
    """Solo tablas temporales con nombres aleatorios. Cerrar la sesión al terminar."""
    names = "data_providers taxpayers taxpayer_addresses taxpayer_activities economic_activities"
    prefix = "test_" + uuid4().hex[:12] + "_"
    tables = re.compile(r"\b(" + "|".join(names.split()) + r")\b")
    with db.cursor() as cur:
        for name in names.split():
            cur.execute(f"CREATE TEMPORARY TABLE {prefix}{name} LIKE {name}")

    class Session:
        begin, commit, rollback = db.begin, db.commit, db.rollback

        def cursor(self):
            cur = db.cursor()
            execute = cur.execute
            cur.execute = lambda sql, args=None: execute(tables.sub(prefix + r"\1", sql), args)
            return cur

    def connect():
        return nullcontext(Session())

    def read():
        return read_taxpayer(connect, RUT, PROVIDER)

    with connect() as session, session.cursor() as cur:
        cur.execute("INSERT INTO data_providers (code,name,enabled,cache_ttl_hours) "
                    "VALUES (%s,'Demo',1,24)", (PROVIDER,))
        db.commit()
        save_taxpayer(connect, PROVIDER, SAMPLE)
        save_taxpayer(connect, PROVIDER, SAMPLE)
        cur.execute("SELECT COUNT(*) AS n FROM taxpayers")
        assert cur.fetchone()["n"] == 1
        row = read()
        assert row["business_activity"] == "Software" and len(row["addresses"]) == 1
        partial = SAMPLE | dict(business_name=" ", dte_email=None, addresses=[],
                                activities=SAMPLE["activities"] + [{"code": "02", "description": "QA"}],
                                activity_choice_required=True, data_version="v2")
        save_taxpayer(connect, PROVIDER, partial)
        row = read()
        assert row["business_name"] == "Demo" and row["dte_email"] == SAMPLE["dte_email"]
        assert row["activity_choice_required"] and row["business_activity"] is None
        assert len(row["activities"]) == 2 and len(row["addresses"]) == 1
        assert row["data_version"] == "v2"
        with patch.object(Session, "commit", side_effect=ConnectionError):
            try:
                save_taxpayer(connect, PROVIDER, SAMPLE)
            except ConnectionError:
                pass
            else:
                raise AssertionError("No se propagó el fallo de commit")
        assert read() == row
        from api.cache_flow import resolve
        from functools import partial as bind

        fetch = MagicMock(return_value=SAMPLE | {"data_version": "v3"})
        for _ in range(2):
            result = resolve(connect, RUT, PROVIDER, fetch, bind(save_taxpayer, connect),
                             expected_version="v3")
            assert result["data_version"] == "v3"
            assert result["business_activity"] == "Software"
            assert not result["activity_choice_required"]
        fetch.assert_called_once_with(RUT)
        from api import cache_api

        options = {"version": "v4", "ttl_hours": 12}
        payload = partial | dict(data_version="v4", business_name="Demo",
                                 start_date="2020-01-01", addresses=[
                                     dict(full_address="Test 123", type="DOMICILIO",
                                          since="01-01-2020", is_primary=True)])
        payload["activities"] = [dict(a, since="2020-01-01", tax_category="1",
                                      vat_affected=True) for a in partial["activities"]]
        with patch.object(cache_api.nominas, "lookup", return_value=payload) as remote:
            first = cache_api.lookup(RUT, options, connect)
            assert first == cache_api.lookup(RUT, options, connect)
            remote.assert_called_once_with(RUT)
        assert first["business_activity"] is None and first["activity_choice_required"]
        assert first["activities"] == payload["activities"]
        assert first["addresses"][0]["since"] == "01-01-2020"
        assert first["addresses"][0]["type"] == "DOMICILIO"
        assert first["start_date"] == "2020-01-01"
        assert first["dte_email"] is None and "source_meta" not in first
        cur.execute("SELECT COUNT(*) AS n FROM taxpayers")
        assert cur.fetchone()["n"] == 1
        cur.execute("UPDATE taxpayers SET status='MOCK' WHERE rut=%s", (RUT,))
        db.commit()
        try:
            save_taxpayer(connect, PROVIDER, SAMPLE)
        except ValueError:
            pass
        else:
            raise AssertionError("Se sobrescribió una ficha simulada")
        cur.execute("SELECT status FROM taxpayers WHERE rut=%s", (RUT,))
        assert cur.fetchone()["status"] == "MOCK"
