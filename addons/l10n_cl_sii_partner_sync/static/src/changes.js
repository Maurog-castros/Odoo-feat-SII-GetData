export const activity = "l10n_cl_activity_description";
const labels = {
    name: "Razón social",
    street: "Calle",
    street2: "Complemento",
    city: "Comuna",
    city_id: "Comuna registrada",
    state_id: "Región",
    country_id: "País",
    [activity]: "Descripción de la actividad",
    l10n_cl_dte_email: "Correo DTE",
};

export function snapshot(record) {
    const data = record.data;
    return JSON.stringify([record.resId, data.vat, data.parent_id?.id, data.type,
        ...Object.keys(labels).map(k => data[k]?.id ?? data[k])]);
}

export function changes(data, values) {
    const rows = [];
    for (const [key, label] of Object.entries(labels)) {
        if (!(key in data) || !values[key]) continue;
        const current = data[key];
        const raw = values[key];
        const value = Array.isArray(raw) ? { id: raw[0], display_name: raw[1] } : raw;
        if ((current?.id ?? current) === (value?.id ?? value)) continue;
        rows.push({ key, label, value, before: current?.display_name || current || "—",
            after: value.display_name || value, selected: !current,
            address: !["name", activity, "l10n_cl_dte_email"].includes(key) });
    }
    const address = rows.filter(r => r.address);
    if (address.some(r => !r.selected)) {
        for (const row of address) row.selected = false;
    }
    return rows;
}
