/** @odoo-module **/
const regions = "TA AN AT CO VS LI ML BI AR LL AI MA RM LR AP NB".split(" ");
const roman = "I II III IV V VI VII VIII IX X XI XII XIII XIV XV XVI".split(" ");

function normalize(input) {
    const raw = String(input || "").trim().toUpperCase().replace(/^CL/, "").replaceAll(" ", "");
    if (!/^(?:[0-9]{1,8}|[0-9]{1,2}(?:\.[0-9]{3}){1,2})-?[0-9K]$/.test(raw)) return;
    const digits = raw.replace(/[.-]/g, "");
    const body = digits.slice(0, -1);
    const sum = [...body].reverse().reduce((n, d, i) => n + Number(d) * (2 + i % 6), 0);
    if (sum && "0K987654321"[sum % 11] === digits.at(-1)) return body + "-" + digits.at(-1);
}

export async function preview(orm, vat) {
    const rut = normalize(vat);
    if (!rut) throw Error("Revisa el RUT y su dígito verificador.");
    if (location.origin !== "__DEV_ORIGIN__") throw Error("Consulta disponible solo en DEV.");
    const key = await orm.call("ir.config_parameter", "get_param", ["sii_dev_lookup.token"]);
    if (!key) throw Error("Falta configurar el acceso de desarrollo.");
    const response = await fetch("https://cimientodigital.cl/sii-api/api/v1/contribuyentes", {
        method: "POST", credentials: "omit", redirect: "error", cache: "no-store",
        headers: { "Content-Type": "application/json", Authorization: "Bearer " + key },
        body: JSON.stringify({ rut }), signal: AbortSignal.timeout(18000),
    });
    if (response.status === 404) throw Error("No se encontró una ficha para este RUT.");
    if (response.status === 429) throw Error("Se agotó la cuota de consultas.");
    if (!response.ok) throw Error("La consulta SII falló (" + response.status + ").");
    const data = await response.json();
    if (data.mock !== false || normalize(data.rut) !== rut) throw Error("Respuesta sin coincidencia de RUT.");
    const values = { name: data.business_name, l10n_cl_dte_email: data.dte_email };
    const acts = data.activities || [];
    if (acts.length && !data.ended_date && data.source === "SII_NOMINAS_PJ" &&
        acts.every(a => a.vat_affected === true && a.tax_category === "1")) {
        values.l10n_cl_sii_taxpayer_type = "1";
    }
    const multiple = acts.length > 1 || data.activity_choice_required;
    const choices = multiple ? [...new Set(acts.map(a => a.description?.trim()).filter(Boolean))] : [];
    if (!multiple) values.l10n_cl_activity_description = data.business_activity;
    const [cl] = await orm.searchRead("res.country", [["code", "=", "CL"]], ["name"]);
    values.country_id = [cl.id, cl.name];
    const homes = (data.addresses || []).filter(a => a.type === "DOMICILIO");
    if (homes.length === 1) {
        const home = homes[0];
        const [street, ...extra] = (home.full_address || "").split(", ");
        Object.assign(values, { street, street2: extra.join(", "), city: home.commune });
        const region = regions[roman.indexOf(home.region?.trim().toUpperCase().split(" ")[0])];
        const domain = [["country_id", "=", cl.id]];
        if (region) {
            const [state] = await orm.searchRead("res.country.state", [...domain, ["code", "=", "CL-" + region]], ["name"]);
            if (state) {
                values.state_id = [state.id, state.name];
                domain.push(["state_id", "=", state.id]);
            }
        }
        if (home.commune) {
            const cities = await orm.searchRead("res.city", [...domain, ["name", "=ilike", home.commune]], ["name", "state_id"], { limit: 2 });
            if (cities.length === 1 && cities[0].name.toLowerCase() === home.commune.toLowerCase()) {
                values.city_id = [cities[0].id, cities[0].name];
                if (cities[0].state_id) values.state_id = cities[0].state_id;
            }
        }
    }
    return { values, choices, source: data.source || "SII" };
}
