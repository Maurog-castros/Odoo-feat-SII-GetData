import hashlib
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from api.passenger_wsgi import normalize as api_normalize
from dte_service.rut import normalize
from dte_service.wsgi import make_app
from scripts.padron_dte import build

OWNER = "97004000-5"
TOKEN = "token-de-prueba"


class DteServiceTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.folder = Path(work.name)
        csv = self.folder / "ce_empresas_dwnld_20261217.csv"
        csv.write_text("RUT;RAZON SOCIAL;NUMERO RESOLUCION;FECHA RESOLUCION;MAIL INTERCAMBIO;URL\n"
                       "76997485-7;EMPRESA;80;22-08-2014 ;dte@example.org;\n", encoding="cp1252")
        build(csv, encoding="cp1252", folder=self.folder / "index", company=OWNER,
              cutoff=date(2026, 12, 17))
        self.config = dict(DTE_COMPANY=OWNER, DTE_DATA_DIR=str(self.folder),
                           DTE_API_TOKEN_SHA256=hashlib.sha256(TOKEN.encode()).hexdigest())

    def call(self, query, token=TOKEN, today=date(2026, 12, 18), config=None):
        app = make_app(config or self.config, today=lambda: today)
        seen = {}
        environ = dict(REQUEST_METHOD="GET", QUERY_STRING=query)
        if token:
            environ["HTTP_AUTHORIZATION"] = "Bearer " + token
        body = b"".join(app(environ, lambda status, headers: seen.update(status=status)))
        return int(seen["status"][:3]), json.loads(body)

    def test_lookup(self):
        self.assertEqual(self.call("rut=76.997.485-7"),
                         (200, dict(rut="76997485-7", dte_email="dte@example.org", cutoff="2026-12-17")))
        self.assertEqual(self.call("rut=76997485-K")[0], 400)
        self.assertEqual(self.call("rut=11111111-1")[0], 404)

    def test_auth_and_freshness(self):
        self.assertEqual(self.call("rut=76997485-7", token=None)[0], 401)
        self.assertEqual(self.call("rut=76997485-7", token="otro")[0], 401)
        self.assertEqual(self.call("rut=76997485-7", config=dict(self.config, DTE_API_TOKEN_SHA256=""))[0], 401)
        self.assertEqual(self.call("rut=76997485-7", today=date(2026, 12, 21))[0], 503)
        self.assertEqual(self.call("rut=76997485-7", config=dict(self.config, DTE_COMPANY="76997485-7"))[0], 503)

    def test_normalize_matches_api(self):
        for value in ["76.997.485-7", "CL 76997485-7", "76997485-k", "1-9", "123", None, "12.345.678-5"]:
            self.assertEqual(normalize(value), api_normalize(value), value)
