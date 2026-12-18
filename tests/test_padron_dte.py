import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from scripts.padron_dte import build, lookup

OWNER = "97004000-5"
DAY = date(2026, 1, 1)
ROW = '76.997.485-7;"Compañía; ejemplo";80;22-08-2014 ;Dte@EXAMPLE.ORG;\n'


class DirectoryTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.folder = Path(work.name)
        self.csv = self.folder / "test.csv"
        self.csv.write_text(ROW, encoding="utf8")

    def test_preview(self):
        self.assertEqual(build(self.csv)["accepted"], 1)
        self.assertEqual(list(self.folder.iterdir()), [self.csv])

    def test_conflict_and_invalid(self):
        self.csv.write_text(ROW * 2 + ROW.replace("Dte@", "Otro@") + ROW
                            + ROW.replace("485-7", "485-9")
                            + ROW.replace("Dte@EXAMPLE.ORG", "")
                            + ROW.replace("Dte@", "=Dte@"), encoding="cp1252")
        self.assertEqual(build(self.csv, encoding="cp1252"),
                         dict(rows=7, conflicts=1, accepted=0, invalid_rut=1,
                              invalid_email=1, missing_email=1))

    def test_isolation_and_failed_replacement(self):
        build(self.csv, folder=self.folder, company=OWNER, cutoff=DAY)
        self.assertIsNone(lookup(self.folder, OWNER, "76997485-7", min_date=DAY+timedelta(days=1)))
        self.assertIsNone(lookup(self.folder, "76997485-7", "76997485-7", min_date=DAY))
        with self.assertRaises(ValueError):
            build(self.csv, folder=self.folder, company=OWNER, cutoff=DAY)
        self.csv.write_text("RUT;Nombre;Res;Fecha;Correo comercial\n"+ROW, encoding="utf8")
        with self.assertRaises(ValueError):
            build(self.csv, folder=self.folder, company=OWNER, cutoff=DAY+timedelta(days=1))
        self.assertEqual(lookup(self.folder, OWNER, "76997485-7", min_date=DAY), "Dte@example.org")

    def test_sii_format_2026(self):
        # Encabezado real con URL, razón social con ';' sin comillas y registro partido en dos líneas.
        self.csv.write_text("RUT;RAZON SOCIAL;NUMERO RESOLUCION;FECHA RESOLUCION;MAIL INTERCAMBIO;URL\n"
                            "76106153-4;INDIO MUERTO SPA; IM SPA;86;01-09-2005 ;Dte@sii.cl;www.x.cl\n"
                            "79849720-0;CONFECCIONES TEXTILES EN LIQUIDACIÓN\n"
                            ";99;21-10-2014 ;otro@example.org;\n\r\n"
                            "77309198-6;SIN CORREO;99;21-10-2014 ;;\n"
                            "76999999-0;CORTADO\n", encoding="cp1252")
        self.assertEqual(build(self.csv, encoding="cp1252"),
                         dict(rows=3, missing_email=1, conflicts=0, accepted=2, malformed=1))

    def test_header_and_duplicates(self):
        self.csv.write_text("RUT;Nombre;Res;Fecha;Mail de contacto;\n"+ROW*2, encoding="utf-8-sig")
        self.assertEqual(build(self.csv)["accepted"], 1)
