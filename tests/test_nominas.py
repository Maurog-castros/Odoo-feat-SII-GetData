import contextlib
import datetime
import gzip
import io
import json
import socket
import tempfile
import urllib.error
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from api import access, nominas
from api import passenger_wsgi as api
from scripts import build_nominas, package_nominas

NAMES = ("RUT\tDV\tCOD_SUBTIPO\tRAZON_SOCIAL\tFECHA_INICIO_VIG\tFECHA_TG_VIG\n"
         "97004000\t5\t218\tBANCO DE PRUEBA\t01-01-1993\t\n"
         "76000006\tk\t223\tCERRADA SPA\t02-03-2015\t30-06-2020\n"
         "430297\tK\t212\tDV INVALIDO EIRL\t\t\n"
         "76000003\t5\t223\tPRIMERA SPA\t01-01-2020\t\n"
         "76000003\t5\t223\tOTRA SPA\t01-01-2020\t\n"
         "76000021\t3\t223\tREPETIDA SPA\t01-01-2021\t\n"
         "76000021\t3\t223\tREPETIDA SPA\t01-01-2021\t\n")
ADDRESS_HEADER = ("RUT\tDV\tVIGENCIA\tFECHA\tTIPO_DIRECCION\tCALLE\tNUMERO\tBLOQUE\t"
                  "DEPARTAMENTO\tVILLA_POBLACION\tCIUDAD\tCOMUNA\tREGION\n")
DOMICILE = ADDRESS_HEADER + (
    "97004000\t5\tN\t2010-01-01\tDOMICILIO\tVIEJA\t1\t\t\t\tSANTIAGO\tSANTIAGO\tXIII REGION METROPOLITANA\n"
    "97004000\t5\tS\t2024-05-29\tDOMICILIO\tAHUMADA\t251\t\t\t\tSANTIAGO\tSANTIAGO\tXIII REGION METROPOLITANA\n"
    "97004000\t9\tS\t2025-01-01\tDOMICILIO\tAJENA\t9\t\t\t\tSANTIAGO\tSANTIAGO\tXIII REGION METROPOLITANA\n")
BRANCH = ADDRESS_HEADER + (
    "97004000\t5\tS\t2016-09-13\tSUCURSAL\t12 NORTE\t785\t\t\t\tVINA DEL MAR\tVINA DEL MAR\tV REGION VALPARAISO\n"
    "97004000\t5\tS\t2016-09-13\tSUCURSAL\t12 NORTE\t785\t\t\t\tVINA DEL MAR\tVINA DEL MAR\tV REGION VALPARAISO\n")
ACTIVITIES = ("RUT\tDV\tCODIGO ACTIVIDAD\tDESC. ACTIVIDAD ECONOMICA\tFECHA\tAFECTA A IVA\tCATEGORIA TRIBUTARIA\n"
              "97004000\t5\t641990\tOTROS TIPOS DE INTERMEDIACION MONETARIA\t06-02-2008\tS\t1\n"
              "97004000\t5\t641910\tACTIVIDADES BANCARIAS\t01-01-1993\tS\t1\n"
              "97004000\t9\t999999\tACTIVIDAD AJENA\t01-01-2000\tS\t1\n"
              "76000021\t3\t620100\tPROGRAMACION INFORMATICA\t01-01-2021\tS\t1\n"
              "76000021\t3\t620100\tPROGRAMACION INFORMATICA\t01-01-2021\tS\t1\n")


def write_zips(folder):
    for name, members in {"PUB_NOMBRES_PJ.zip": {"PUB_NOMBRES_PJ.txt": NAMES},
                          "PUB_NOM_DIRECCIONES.zip": {"PUB_NOM_DOMICILIO.txt": DOMICILE,
                                                      "PUB_NOM_SUCURSAL.txt": BRANCH},
                          "PUB_NOM_ACTECOS.zip": {"PUB_NOM_ACTECOS.txt": ACTIVITIES}}.items():
        with zipfile.ZipFile(Path(folder, name), "w") as archive:
            for member, text in members.items():
                archive.writestr(member, text.encode("utf-8"))


class BuildTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        write_zips(self.tmp.name)
        self.out = Path(self.tmp.name, "out")
        with contextlib.redirect_stdout(io.StringIO()):
            build_nominas.main([self.tmp.name, str(self.out), "--version", "20261125",
                                "--published", "2026-11-25"])

    def read_shard(self, number):
        data = Path(self.out, "20261125", f"{number:03d}.jsonl.gz").read_bytes()
        return [json.loads(line) for line in gzip.decompress(data).decode().splitlines() if line]

    def test_shards_and_manifest(self):
        manifest = json.loads(Path(self.out, "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual((manifest["version"], manifest["shards"], manifest["taxpayers"]),
                         ("20261125", 1000, 3))
        self.assertEqual(manifest["rejected"], {"dv_invalid": 1, "duplicate_conflict": 1,
                                                "duplicate_same": 1, "dv_mismatch": 2})
        self.assertEqual(manifest["published"], "2026-11-25")
        self.assertEqual(len(list(Path(self.out, "20261125").iterdir())), 1000)
        closed = self.read_shard(76000006 % 1000)[0]
        self.assertEqual((closed["rut"], closed["ended_date"]), ("76000006-K", "2020-06-30"))

    def test_rejects_ambiguous_and_foreign_rows(self):
        ruts = {item["rut"] for n in range(1000) for item in self.read_shard(n)}
        self.assertEqual(ruts, {"97004000-5", "76000006-K", "76000021-3"})
        repeated = self.read_shard(76000021 % 1000)[0]
        self.assertEqual([a["code"] for a in repeated["activities"]], ["620100"])

    def test_record(self):
        bank = self.read_shard(97004000 % 1000)[0]
        self.assertEqual(bank["rut"], "97004000-5")
        self.assertEqual(bank["start_date"], "1993-01-01")
        self.assertEqual([a["full_address"] for a in bank["addresses"]], ["AHUMADA 251", "12 NORTE 785"])
        self.assertEqual([a["is_primary"] for a in bank["addresses"]], [True, False])
        self.assertEqual(bank["addresses"][1]["commune"], "Vina Del Mar")
        self.assertEqual([a["code"] for a in bank["activities"]], ["641910", "641990"])
        self.assertTrue(all("is_primary" not in a for a in bank["activities"]))

    def test_private_archive_without_network(self):
        target = Path(self.out).parent / "nominas.zip"
        package_nominas.package(self.out, target)
        with patch.object(nominas, "ARCHIVE", target), patch.object(nominas, "fetch",
                side_effect=AssertionError("Acceso externo")):
            self.assertEqual(nominas.lookup("97004000-5")["business_name"], "BANCO DE PRUEBA")
            self.assertIsNone(nominas.lookup("97004001-3"))
            target.write_bytes(b"invalid")
            with self.assertRaises(zipfile.BadZipFile):
                nominas.lookup("97004000-5")

    def test_lookup_reads_manifest_and_shard(self):
        root = self.out

        def fake_fetch(config, key, timeout=6):
            path = Path(root, key.removeprefix(config["prefix"]))
            return path.read_bytes() if path.exists() else None

        nominas._manifest.update(at=0.0, data=None)
        nominas._shards.clear()
        config = {"prefix": "nominas/"}
        with patch.object(nominas, "fetch", side_effect=fake_fetch) as fetch:
            data = nominas.lookup("97004000-5", config)
            self.assertIsNone(nominas.lookup("97004001-3", config))
            self.assertEqual(nominas.lookup("97004000-5", config)["rut"], "97004000-5")
        self.assertEqual(fetch.call_count, 3)  # manifiesto + 2 shards; el tercero sale de caché
        self.assertFalse(data["mock"])
        self.assertEqual(data["business_name"], "BANCO DE PRUEBA")
        self.assertIsNone(data["business_activity"])  # dos actividades: elige el usuario
        self.assertTrue(data["activity_choice_required"])
        self.assertEqual((data["source"], data["data_version"]), ("SII_NOMINAS_PJ", "20261125"))


class ReaderTests(unittest.TestCase):
    def setUp(self):
        nominas._manifest.update(at=0.0, data=None)
        nominas._shards.clear()

    def lookup(self, rut, lines):
        shard = gzip.compress("\n".join(json.dumps(x) for x in lines).encode())
        manifest = json.dumps({"source": "SII_NOMINAS_PJ", "version": "v1", "shards": 1000}).encode()
        fetch = lambda config, key, timeout=6: manifest if key.endswith("manifest.json") else shard
        with patch.object(nominas, "fetch", side_effect=fetch):
            return nominas.lookup(rut, {"prefix": "nominas/"})

    def item(self, rut, activities=()):
        return {"rut": rut, "business_name": "X", "legal_subtype": "223", "start_date": None,
                "ended_date": None, "addresses": [], "activities": list(activities)}

    def activity(self, code, primary=None):
        entry = {"code": code, "description": "ACT " + code, "since": None,
                 "vat_affected": True, "tax_category": "1"}
        return entry | ({"is_primary": primary} if primary is not None else {})

    def test_only_exact_unique_rut(self):
        self.assertIsNone(self.lookup("97004000-5", [self.item("97004000-5"), self.item("97004000-5")]))
        self.setUp()
        self.assertIsNone(self.lookup("97004000-5", [{"business_name": "SIN RUT"}, self.item("97004000-K")]))
        self.setUp()
        self.assertEqual(self.lookup("97004000-5", [self.item("97004000-5")])["rut"], "97004000-5")

    def test_activity_choice(self):
        single = self.lookup("97004000-5", [self.item("97004000-5", [self.activity("641910")])])
        self.assertEqual((single["business_activity"], single["activity_choice_required"]),
                         ("ACT 641910", False))
        self.setUp()
        # Datos ya publicados con is_primary inferido: el lector lo ignora.
        multiple = self.lookup("97004000-5", [self.item("97004000-5", [
            self.activity("641990", True), self.activity("641910", False)])])
        self.assertIsNone(multiple["business_activity"])
        self.assertTrue(multiple["activity_choice_required"])
        self.assertEqual([a["code"] for a in multiple["activities"]], ["641910", "641990"])
        self.assertTrue(all("is_primary" not in a for a in multiple["activities"]))
        self.setUp()
        none = self.lookup("97004000-5", [self.item("97004000-5")])
        self.assertEqual((none["business_activity"], none["activity_choice_required"]), (None, False))


class SignatureTests(unittest.TestCase):
    CONFIG = {"bucket": "examplebucket", "region": "us-east-1", "prefix": "nominas/",
              "access_key_id": "AKIAIOSFODNN7EXAMPLE",
              "secret_access_key": "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY"}
    NOW = datetime.datetime(2013, 5, 24, tzinfo=datetime.timezone.utc)

    def test_shape(self):
        request = nominas.signed_request(self.CONFIG, "nominas/20261125/004.jsonl.gz", self.NOW)
        self.assertEqual(request.full_url,
                         "https://examplebucket.s3.us-east-1.amazonaws.com/nominas/20261125/004.jsonl.gz")
        auth = request.get_header("Authorization")
        self.assertTrue(auth.startswith("AWS4-HMAC-SHA256 Credential=AKIAIOSFODNN7EXAMPLE/"
                                        "20130524/us-east-1/s3/aws4_request, "
                                        "SignedHeaders=host;x-amz-content-sha256;x-amz-date, Signature="))

    def test_matches_botocore(self):
        try:
            from botocore.auth import SigV4Auth
            from botocore.awsrequest import AWSRequest
            from botocore.credentials import Credentials
        except ImportError:
            self.skipTest("botocore no instalado")
        request = nominas.signed_request(self.CONFIG, "nominas/manifest.json", self.NOW)
        reference = AWSRequest(method="GET", url=request.full_url, headers={
            "x-amz-content-sha256": nominas.EMPTY_SHA256})
        signer = SigV4Auth(Credentials(self.CONFIG["access_key_id"],
                                       self.CONFIG["secret_access_key"]), "s3", "us-east-1")
        with patch("botocore.auth.get_current_datetime", return_value=self.NOW.replace(tzinfo=None)):
            signer.add_auth(reference)
        self.assertEqual(request.get_header("Authorization"), reference.headers["Authorization"])


class RouteTests(unittest.TestCase):
    def test_scopes_are_independent(self):
        key = {"enabled": 1, "environment": "DEV", "scopes": json.dumps(["mock:read"])}
        self.assertTrue(access.allowed(key))
        self.assertFalse(access.allowed(key, "sii:read"))
        self.assertTrue(access.allowed(key | {"scopes": json.dumps(["sii:read"])}, "sii:read"))

    def request(self, rut):
        body = json.dumps({"rut": rut}).encode()
        env = {"PATH_INFO": api.REAL_ROUTE, "REQUEST_METHOD": "POST",
               "CONTENT_LENGTH": str(len(body)), "wsgi.input": io.BytesIO(body)}
        return api.query(env, None, True)

    @patch.object(api.nominas, "lookup")
    def test_real_lookup(self, lookup):
        self.assertEqual(self.request("97004000-1")[0][:3], "400")
        lookup.assert_not_called()
        lookup.return_value = None
        self.assertEqual(self.request("97.004.000-5")[0][:3], "404")
        self.assertEqual(lookup.call_args.args[0], "97004000-5")
        lookup.return_value = {"mock": False, "rut": "97004000-5"}
        self.assertEqual(self.request("97004000-5")[0][:3], "200")
        lookup.side_effect = OSError
        self.assertEqual(self.request("97004000-5")[0][:3], "503")

    def test_logs_with_route(self):
        class Cursor:
            def __init__(self):
                self.calls = []

            def execute(self, sql, args=()):
                self.calls.append((sql, args))

            def fetchone(self):
                sql = self.calls[-1][0]
                if "GET_LOCK" in sql:
                    return {"acquired": 1}
                if "UTC_TIMESTAMP(6)" in sql:
                    return {"stamp": datetime.datetime(2026, 12, 18)}
                if "COUNT(*)" in sql:
                    return {"daily": 0, "monthly": 0}
                return None

        key = {"id": 7, "client_id": 3, "scopes": '["sii:read"]', "enabled": 1,
               "environment": "DEV", "daily_limit": 10, "monthly_limit": 10, "valid": 1}
        cursor = Cursor()
        with patch.object(access, "identify", return_value=key):
            status, _ = access.serve(cursor, {}, [], lambda: ("200 OK", {}), "sii:read", api.REAL_ROUTE)
        self.assertEqual(status, "200 OK")
        call = [c for c in cursor.calls if c[0].startswith("CALL")][0]
        self.assertEqual(call[0], "CALL api_log_request(%s,%s,%s,%s,%s)")
        self.assertEqual(call[1][:3], (7, api.REAL_ROUTE, 200))
        with patch.object(access, "identify", return_value=key | {"scopes": '["mock:read"]'}):
            status, _ = access.serve(Cursor(), {}, [], None, "sii:read", api.REAL_ROUTE)
        self.assertEqual(status[:3], "403")


class ErrorTests(unittest.TestCase):
    SECRET = "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY"
    CONFIG = {"bucket": "examplebucket", "region": "us-east-1", "prefix": "nominas/",
              "access_key_id": "AKIAIOSFODNN7EXAMPLE", "secret_access_key": SECRET}

    def setUp(self):
        nominas._manifest.update(at=0.0, data=None)
        nominas._shards.clear()

    def http_error(self, code):
        return urllib.error.HTTPError("https://examplebucket.s3.amazonaws.com/x", code,
                                      "error", {}, io.BytesIO(b"<Error/>"))

    @patch("urllib.request.urlopen")
    def test_fetch_statuses(self, urlopen):
        urlopen.side_effect = self.http_error(404)
        self.assertIsNone(nominas.fetch(self.CONFIG, "nominas/manifest.json"))
        self.assertEqual(urlopen.call_args.kwargs["timeout"], 6)
        for error in (self.http_error(403), socket.timeout("timed out"),
                      urllib.error.URLError("unreachable")):
            urlopen.side_effect = error
            with self.subTest(error=type(error).__name__), self.assertRaises(OSError):
                nominas.fetch(self.CONFIG, "nominas/manifest.json")

    @patch("urllib.request.urlopen")
    def test_missing_manifest_is_unavailable(self, urlopen):
        urlopen.side_effect = self.http_error(404)
        with self.assertRaises(LookupError):
            nominas.lookup("97004000-5", self.CONFIG)

    def test_incomplete_config_names_keys_only(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, ".siis3.json")
            path.write_text(json.dumps({"bucket": "b", "secret_access_key": self.SECRET}), encoding="utf-8")
            with self.assertRaises(ValueError) as caught:
                nominas.load_config(path)
        self.assertIn("access_key_id", str(caught.exception))
        self.assertNotIn(self.SECRET, str(caught.exception))

    @patch.object(nominas, "load_config")
    @patch("urllib.request.urlopen")
    def test_route_hides_secrets_on_failure(self, urlopen, load_config):
        load_config.return_value = self.CONFIG
        body = json.dumps({"rut": "97004000-5"}).encode()
        for error in (self.http_error(403), socket.timeout("timed out"), self.http_error(404)):
            self.setUp()
            urlopen.side_effect = error
            env = {"PATH_INFO": api.REAL_ROUTE, "REQUEST_METHOD": "POST",
                   "CONTENT_LENGTH": str(len(body)), "wsgi.input": io.BytesIO(body)}
            log = io.StringIO()
            with self.subTest(error=type(error).__name__), contextlib.redirect_stderr(log):
                status, data = api.query(env, None, True)
                self.assertEqual(status[:3], "503")
                self.assertEqual(data, {"error": "Fuente tributaria no disponible"})
                text = log.getvalue() + json.dumps(data)
                for secret in (self.SECRET, self.CONFIG["access_key_id"], "Signature=", "amazonaws"):
                    self.assertNotIn(secret, text)


if __name__ == "__main__":
    unittest.main()
