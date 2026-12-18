export const activity = "l10n_cl_activity_description";
const taxpayer = "l10n_cl_sii_taxpayer_type";
const types = { "1": "IVA afecto 1ª categoría", "2": "Emisor de boletas de honorarios",
    "3": "Consumidor final", "4": "Extranjero" };
const labels = {
    name: "Razón social",
    [taxpayer]: "Tipo de contribuyente (sugerido por las actividades)",
    street: "Calle",
    street2: "Complemento",
    city: "Comuna",
    city_id: "Comuna registrada",
    state_id: "Región",
    country_id: "País",
    [activity]: "Descripción de la actividad",
    l10n_cl_dte_email: "Correo DTE",
    email: "Correo electrónico (usar correo DTE)",
};

export function snapshot(record) {
    const data = record.data;
    return JSON.stringify([record.resId, data.vat, data.parent_id?.id, data.type,
        ...Object.keys(labels).map(k => data[k]?.id ?? data[k])]);
}

export function changes(data, values) {
    const rows = [];
    for (const [key, label] of Object.entries(labels)) {
        if (!(key in data)) continue;
        const current = data[key];
        const raw = key === "email" ? values.l10n_cl_dte_email : values[key];
        if (!raw || (key === "email" && current)) continue;
        // Odoo uppercases the commune when city_id changes.
        if (key === "city" && current && current.trim().toUpperCase() === raw.trim().toUpperCase()) continue;
        const value = Array.isArray(raw) ? { id: raw[0], display_name: raw[1] } : raw;
        if ((current?.id ?? current) === (value?.id ?? value)) continue;
        if (key === taxpayer) {
            rows.push({ key, label, value, before: types[current] || current || "—",
                after: types[value], selected: false, address: false });
            continue;
        }
        rows.push({ key, label, value, before: current?.display_name || current || "—",
            after: value.display_name || value, selected: !current,
            address: !["name", activity, "l10n_cl_dte_email", "email"].includes(key) });
    }
    const address = rows.filter(r => r.address);
    if (address.some(r => !r.selected)) {
        for (const row of address) row.selected = false;
    }
    return rows;
}
