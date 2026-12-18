import requests
from odoo import api, models
from odoo.exceptions import AccessError, UserError

from .lookup import fetch, normalize, proposals, region_code


class Partner(models.Model):
    _inherit = "res.partner"

    @api.model
    def sii_contact_preview(self, vat, partner_id=False):
        if not self.env.user._is_internal() or not self.env.user.has_group(
            "l10n_cl_sii_partner_sync.group_lookup"
        ):
            raise AccessError("No tienes permiso para consultar el SII.")
        if partner_id:
            contact = self.browse(int(partner_id)).exists()
            contact.ensure_one()
            contact.check_access("read")
            contact.check_access("write")
        else:
            self.check_access("create")
        rut = normalize(vat)
        if not rut:
            raise UserError("Revisa el RUT y su dígito verificador en la ficha.")
        key = self.env["ir.config_parameter"].sudo().get_param("sii_partner_sync.api_key")
        if not key:
            raise UserError("Falta configurar la clave de consulta SII en Odoo.")
        try:
            data = fetch(rut, key)
            values, choices = proposals(data)
            code = region_code(data)
        except requests.RequestException:
            raise UserError("No se pudo conectar con la API de contribuyentes.") from None
        except ValueError as exc:
            raise UserError(str(exc)) from None
        except (TypeError, AttributeError, KeyError):
            raise UserError("La ficha recibida tiene un formato inválido.") from None

        chile = self.env.ref("base.cl")
        if code:
            state = self.env["res.country.state"].search([
                ("country_id", "=", chile.id), ("code", "=", code)
            ], limit=1)
            if state:
                values["state_id"] = [state.id, state.name]
        if "city" in values:
            domain = [("country_id", "=", chile.id), ("name", "=ilike", values["city"])]
            if code:
                domain.append(("state_id.code", "=", code))
            cities = self.env["res.city"].search(domain, limit=2)
            if len(cities) == 1 and cities.name.casefold() == values["city"].casefold():
                values["city_id"] = [cities.id, cities.name]
                if cities.state_id:
                    values["state_id"] = [cities.state_id.id, cities.state_id.name]
        values["country_id"] = [chile.id, chile.name]
        return {"values": values, "choices": choices, "source": data.get("source") or "SII"}
