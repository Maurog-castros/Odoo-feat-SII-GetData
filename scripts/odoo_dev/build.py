"""Build a data-only Odoo 19 module for one development database."""
from pathlib import Path
import re
import sys
from zipfile import ZipFile

root = Path(__file__).resolve().parents[2] / "addons/l10n_cl_sii_partner_sync"
module = "sii_dev_lookup"


def build(origin, output):
    if not re.fullmatch(r"https://[a-z0-9-]+\.dev\.odoo\.com", origin):
        raise ValueError("Se necesita un dominio DEV de Odoo.sh")
    with ZipFile(output, "w") as archive:
        def put(name, text):
            archive.writestr(module + "/" + name, text.replace(root.name, module)
                             .replace("sii_lookup", "sii_dev_lookup"))
        put("__manifest__.py", (root / "__manifest__.py").read_text(encoding="utf8")
            .replace("Contactos ·", "Contactos DEV ·")
            .replace('"l10n_cl_sii_partner_sync/static/src/*"', ", ".join(
                repr(f"{module}/static/src/{name}") for name in
                ("changes.js", "preview.js", "button.js", "button.xml"))))
        xml = (root / "partner.xml").read_text(encoding="utf8")
        put("partner.xml", "<odoo>\n    " + xml[xml.index('<record id="partner_form"'):]
            .replace("l10n_cl_sii_partner_sync.group_lookup", "base.group_system"))
        src = root / "static/src"
        for name in ["button.xml", "changes.js"]:
            put("static/src/" + name, (src / name).read_text(encoding="utf8"))
        js = (src / "button.js").read_text(encoding="utf8")
        start = js.index("const result = await this.orm.call")
        end = js.index("await record.isDirty()", start)
        put("static/src/button.js", 'import { preview } from "./preview";\n' + js[:start] + """
        let result;
        try {
            result = await preview(this.orm, vat);
        } catch (error) {
            return warn(error.constructor === Error ? error.message : "No se pudo consultar el SII. Vuelve a intentar.");
        }
        """ + js[end:])
        put("static/src/preview.js", Path(__file__).with_name("preview.js")
            .read_text(encoding="utf8").replace("__DEV_ORIGIN__", origin))


if __name__ == "__main__":
    build(sys.argv[1], sys.argv[2])
