import importlib.util
import unittest
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1] / "addons" / "l10n_cl_sii_partner_sync"
spec = importlib.util.spec_from_file_location("sync_lookup", ROOT / "lookup.py")
lookup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lookup)


class PartnerSync(unittest.TestCase):
    def test_rut(self):
        self.assertEqual(lookup.normalize("CL 76.997.485-7"), "76997485-7")
        for value in (False, "", "76997485-8", "0-0"):
            self.assertIsNone(lookup.normalize(value))

    @patch.object(lookup.requests, "post")
    def test_identity(self, post):
        response = post.return_value
        response.status_code = 200
        for rut, mock in [("97004000-5", False), ("76997485-7", True)]:
            response.json.return_value = dict(rut=rut, mock=mock)
            with self.assertRaises(ValueError):
                lookup.fetch("76997485-7", "test")
        response.json.return_value = dict(rut="76.997.485-7", mock=False)
        lookup.fetch("76997485-7", "test")
        self.assertEqual(post.call_args.kwargs["json"], {"rut": "76997485-7"})
        self.assertFalse(post.call_args.kwargs["allow_redirects"])

    def test_partial(self):
        home = dict(type="DOMICILIO", full_address="Calle 1, 2005", commune="Santiago")
        data = dict(business_name="Empresa", addresses=[home], dte_email=None,
                    activities=[dict(description="A"), dict(description="B")])
        values, choices = lookup.proposals(data)
        self.assertEqual(values, dict(name="Empresa", street="Calle 1", street2="2005", city="Santiago"))
        self.assertEqual(choices, ["A", "B"])
        data["addresses"].append(home)
        self.assertEqual(lookup.proposals(data)[0], {"name": "Empresa"})

    def test_dte_email_never_touches_commercial_email(self):
        values = lookup.proposals(dict(dte_email=" dte@example.org "))[0]
        self.assertEqual(values, {"l10n_cl_dte_email": "dte@example.org"})
        for missing in (None, "", "  "):
            values = lookup.proposals(dict(business_name="Empresa", dte_email=missing))[0]
            self.assertEqual(values, {"name": "Empresa"})

    def test_xml(self):
        for path in ROOT.rglob("*.xml"):
            ElementTree.parse(path)

    def test_type_only_for_consistent_activities(self):
        field = "l10n_cl_sii_taxpayer_type"
        activity = dict(description="A", vat_affected=True, tax_category="1")
        data = dict(source="SII_NOMINAS_PJ", activities=[activity, activity])
        self.assertEqual(lookup.proposals(data)[0][field], "1")
        for other in [dict(activity, vat_affected=False), dict(activity, tax_category="2"), {}]:
            self.assertNotIn(field, lookup.proposals(dict(data, activities=[activity, other]))[0])
        self.assertNotIn(field, lookup.proposals(dict(data, ended_date="2025-01-01"))[0])

    def test_region_without_city_catalog(self):
        home = dict(type="DOMICILIO", region="XIII REGION METROPOLITANA")
        self.assertEqual(lookup.region_code({"addresses": [home]}), "CL-RM")
        self.assertIsNone(lookup.region_code({"addresses": [home, home]}))
        self.assertIsNone(lookup.region_code({"addresses": [dict(home, region="")]}))
