from unittest.mock import patch

from odoo.exceptions import AccessError, UserError
from odoo.tests.common import TransactionCase, new_test_user


class TestContactLookup(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.operator = new_test_user(
            cls.env, login="sii_test_operator",
            groups="base.group_user,base.group_partner_manager,l10n_cl_sii_partner_sync.group_lookup",
        )
        cls.contacts = cls.env["res.partner"].with_user(cls.operator)
        cls.env["ir.config_parameter"].sudo().set_param("sii_partner_sync.api_key", "test-only")

    @patch("odoo.addons.l10n_cl_sii_partner_sync.lookup.requests.post")
    def test_preview_without_writing(self, post):
        post.return_value.status_code = 200
        post.return_value.json.return_value = {
            "mock": False, "rut": "76997485-7", "business_name": "Empresa prueba",
            "addresses": [{"type": "DOMICILIO", "region": "XIII REGION METROPOLITANA",
                           "commune": "Santiago", "full_address": "Calle 1, 2005"}],
        }
        contact = self.env["res.partner"].create({"name": "Anterior"})
        for partner_id in (False, contact.id):
            result = self.contacts.sii_contact_preview("76.997.485-7", partner_id)
            self.assertEqual(post.call_args.kwargs["json"], {"rut": "76997485-7"})
            values = result["values"]
            self.assertEqual(values["street2"], "2005")
            self.assertEqual(self.env["res.country.state"].browse(values["state_id"][0]).code, "CL-RM")
        self.assertEqual(contact.name, "Anterior")
        self.assertFalse(contact.street)

    @patch("odoo.addons.l10n_cl_sii_partner_sync.lookup.requests.post")
    def test_reject_before_request(self, post):
        with self.assertRaises(AccessError):
            self.contacts.with_user(self.env.ref("base.public_user")).sii_contact_preview("76997485-7")
        with self.assertRaises(UserError):
            self.contacts.sii_contact_preview("76997485-8")
        post.assert_not_called()
