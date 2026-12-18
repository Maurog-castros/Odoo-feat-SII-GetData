import { Component, useState } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardWidgetProps } from "@web/views/widgets/standard_widget_props";
import { activity, changes, snapshot } from "./changes";

class Review extends Component {
    static template = "l10n_cl_sii_partner_sync.Review";
    static components = { Dialog };
    static props = ["rows", "choices", "source", "current", "apply", "close"];

    setup() {
        this.state = useState({ rows: this.props.rows, choice: "", busy: false });
    }

    toggle(row, checked) {
        for (const item of this.state.rows) {
            if (item.key === row.key || (row.address && item.address)) item.selected = checked;
        }
    }

    async confirm() {
        if (this.state.busy) return;
        this.state.busy = true;
        try {
            const patch = Object.fromEntries(this.state.rows.filter(r => r.selected)
                .map(r => [r.key, r.value]));
            if (this.state.choice) patch[activity] = this.state.choice;
            if (Object.keys(patch).length) await this.props.apply(patch);
            this.props.close();
        } finally {
            this.state.busy = false;
        }
    }
}

export class Lookup extends Component {
    static template = "l10n_cl_sii_partner_sync.Lookup";
    static props = standardWidgetProps;

    setup() {
        this.orm = useService("orm");
        this.dialog = useService("dialog");
        this.notice = useService("notification");
        this.state = useState({ busy: false });
    }

    async lookup() {
        if (this.state.busy) return;
        const record = this.props.record;
        this.state.busy = true;
        try {
            // Flush pending input and onchange events without saving the contact.
            await record.isDirty();
            if (this.props.record === record) await this.preview(record);
        } finally {
            this.state.busy = false;
        }
    }

    async preview(record) {
        const vat = record.data.vat;
        const warn = message => this.notice.add(message, { type: "warning" });
        if (!vat || !vat.trim()) return warn("Completa el RUT en la ficha de contacto.");
        const initial = snapshot(record);
        const stale = () => this.props.record !== record || snapshot(record) !== initial;
        const retry = "La ficha cambió. Vuelve a consultar el RUT actual.";
        const result = await this.orm.call("res.partner", "sii_contact_preview",
            [vat, record.resId || false]);
        await record.isDirty();
        if (stale()) return warn(retry);
        const { values, source } = result;
        if (record.data.country_id && record.data.country_id.id !== values.country_id[0]) {
            return warn("Verifica el país del contacto. La consulta corresponde a Chile.");
        }
        const rows = changes(record.data, values);
        const choices = activity in record.data ? result.choices : [];
        if (!rows.length && !choices.length) {
            return this.notice.add("Sin cambios disponibles para esta ficha.", { type: "info" });
        }
        this.dialog.add(Review, {
            rows, choices, source, current: record.data[activity] || "—",
            apply: async patch => {
                if (stale()) return warn(retry);
                await record.update(patch);
                this.notice.add("Datos aplicados a la ficha. Guarda para conservarlos.",
                    { type: "success" });
            },
        });
    }
}

registry.category("view_widgets").add("sii_lookup", { component: Lookup });
