import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts import sii_cert


def response(content_type, body):
    r = mock.MagicMock(status_code=200, headers={"content-type": content_type}, text=body.decode("latin-1"))
    r.iter_content.return_value = [body]
    r.__enter__.return_value = r
    return r


class DownloadTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.folder = Path(work.name)

    def test_saves_named_file_atomically(self):
        body = b"RUT;RAZON SOCIAL\n" + b"x" * (1 << 20)
        http = mock.Mock(get=mock.Mock(return_value=response(
            "application/octet-stream;filename=ce_empresas_dwnld_20261217.csv", body)))
        target = sii_cert.download(http, self.folder)
        self.assertEqual(target.name, "ce_empresas_dwnld_20261217.csv")
        self.assertEqual(target.read_bytes(), body)
        self.assertEqual([p.name for p in self.folder.iterdir()], [target.name])

    def test_rejects_html_and_small_files(self):
        page = "<p>No ha sido posible. Esto debido a que no est&aacute; autorizado</p>".encode()
        http = mock.Mock(get=mock.Mock(return_value=response("text/html", page)))
        with self.assertRaisesRegex(sii_cert.SiiError, "usuario autorizado"):
            sii_cert.download(http, self.folder)
        http.get.return_value = response("text/plain;filename=ce_empresas_dwnld_20261217.csv", b"x")
        with self.assertRaisesRegex(sii_cert.SiiError, "pequeño"):
            sii_cert.download(http, self.folder)
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_sync_indexes_once_and_keeps_latest_csv(self):
        rows = ("RUT;RAZON SOCIAL;NUMERO RESOLUCION;FECHA RESOLUCION;MAIL INTERCAMBIO;URL\n"
                "76997485-7;EMPRESA;80;22-08-2014 ;dte@example.org;\n")
        for name in ("ce_empresas_dwnld_20261216.csv", "ce_empresas_dwnld_20261217.csv"):
            (self.folder / name).write_text(rows, encoding="cp1252")
        latest = self.folder / "ce_empresas_dwnld_20261217.csv"
        self.assertEqual(sii_cert.sync(latest, self.folder, "97004000-5")["accepted"], 1)
        self.assertIsNone(sii_cert.sync(latest, self.folder, "97004000-5"))
        self.assertEqual(sorted(p.name for p in self.folder.glob("*.csv")), [latest.name])
        self.assertTrue((self.folder / "index" / "97004000-5.dte.sqlite").is_file())

    def test_mask(self):
        self.assertEqual(sii_cert.mask("dte@example.org"), "dt***@example.org")
        self.assertEqual(sii_cert.mask(None), "-")
