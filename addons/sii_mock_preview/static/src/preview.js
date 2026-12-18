/** @odoo-module **/

import { Component, useState, xml } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

class MockPreview extends Component {
    static template = xml`
        <div class="h-100 overflow-auto p-4 bg-light">
            <main class="mx-auto card p-4" style="max-width: 780px">
                <h2>Probar consulta por RUT</h2>
                <p class="text-muted">Datos ficticios de MariaDB. Esta prueba no consulta al SII ni modifica contactos.</p>
                <form class="d-flex gap-2 flex-wrap" t-on-submit.prevent="load">
                    <select aria-label="RUT de prueba" class="form-select w-auto" t-model="state.rut" t-on-change="reset" t-att-disabled="state.busy">
                        <option value="99000001-8">99.000.001-8 · Ficha completa</option>
                        <option value="99000005-0">99.000.005-0 · Sin correo DTE</option>
                        <option value="99000014-K">99.000.014-K · Varias direcciones y actividades</option>
                        <option value="99000002-6">99.000.002-6 · Sin ficha</option>
                    </select>
                    <button class="btn btn-primary" t-att-disabled="state.busy">
                        <t t-esc="state.busy ? 'Consultando…' : 'Consultar API'"/>
                    </button>
                </form>
                <section aria-live="polite" class="mt-4">
                    <div t-if="state.error" class="alert alert-warning" t-esc="state.error"/>
                    <article t-if="state.data">
                        <t t-set="p" t-value="state.data"/>
                        <h3 t-esc="p.business_name"/>
                        <p>RUT <t t-esc="p.rut"/></p>
                        <h5>Correo DTE</h5><p t-esc="p.dte_email || 'Sin información'"/>
                        <h5>Giro declarado</h5><p t-esc="p.business_activity || 'Sin información'"/>
                        <h5>Direcciones</h5>
                        <p t-foreach="p.addresses" t-as="a" t-key="a_index">
                            <t t-esc="a.full_address"/>, <t t-esc="a.commune"/>, <t t-esc="a.region"/>
                        </p>
                        <h5>Actividades económicas</h5>
                        <p t-foreach="p.activities" t-as="g" t-key="g.code" t-esc="g.description"/>
                    </article>
                </section>
            </main>
        </div>`;
    setup() {
        this.orm = useService("orm");
        this.state = useState({ rut: "99000001-8", busy: false, data: null, error: "" });
    }
    reset() {
        Object.assign(this.state, { data: null, error: "" });
    }
    async load() {
        if (this.state.busy) return;
        const rut = this.state.rut;
        Object.assign(this.state, { busy: true, data: null, error: "" });
        try {
            const key = await this.orm.call("ir.config_parameter", "get_param", ["sii_mock_preview.token"]);
            if (!key) throw new Error();
            const response = await fetch("https://getcontribuyentes.maurocastro.cl/api/v1/mock/contribuyentes", {
                method: "POST", credentials: "omit", redirect: "error",
                headers: { "Content-Type": "application/json", Authorization: "Bearer " + key },
                body: JSON.stringify({ rut }), signal: AbortSignal.timeout(10000),
            });
            const data = await response.json();
            if (response.status === 429) {
                this.state.error = "Se agotó la cuota de consultas de prueba.";
            } else if ([401, 403].includes(response.status)) {
                this.state.error = "La aplicación no está autorizada para consultar. Revisa la clave y sus permisos.";
            } else if (response.status === 404) {
                this.state.error = "No hay una ficha de prueba para este RUT.";
            } else if (response.ok && data.mock === true && data.rut === rut) {
                this.state.data = data;
            } else {
                throw new Error();
            }
        } catch {
            this.state.error = "No se pudo verificar la ficha. Revisa la conexión y los permisos de prueba.";
        } finally {
            this.state.busy = false;
        }
    }
}

registry.category("actions").add("sii_mock_preview.lookup", MockPreview);
