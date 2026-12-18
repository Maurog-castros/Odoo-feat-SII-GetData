// Ejecutar con Node, jsdom 26 y @odoo/owl 2. Simula los servicios web de Odoo.
const { JSDOM } = require("jsdom");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const root = path.join(__dirname, "../addons/l10n_cl_sii_partner_sync/static/src");
const read = name => fs.readFileSync(path.join(root, name), "utf8");
const { window: w } = new JSDOM("<body></body>", {
    runScripts: "outside-only", pretendToBeVisual: true,
});
w.eval(fs.readFileSync(path.join(path.dirname(require.resolve("@odoo/owl")), "owl.iife.js"), "utf8"));
const { mount, Component, xml } = w.owl;
class Dialog extends Component {
    static template = xml`<div><t t-slot="default"/><t t-slot="footer"/></div>`;
}
let modal, sent, applied, resolve;
const services = {
    orm: { call(model, method, args) {
        sent = args;
        return new Promise(done => { resolve = done; });
    }},
    dialog: { add(component, props) { modal = { component, props }; } },
    notification: { add() {} },
};
Object.assign(w, { Dialog, services });
w.eval(`
    const { Component, useState } = owl;
    const standardWidgetProps = { record: Object };
    const useService = name => services[name];
    const registry = { category: () => ({ add: (key, item) => window.Lookup = item.component }) };
    ${read("changes.js").replaceAll("export ", "")}
    ${read("button.js").replace(/^import .*$/gm, "").replaceAll("export ", "")}
`);
const templates = read("button.xml");
const tick = () => new Promise(done => setTimeout(done, 50));
async function run() {
    const dte = { l10n_cl_dte_email: "dte@example.test" };
    const rows = w.changes({ ...dte, email: false, street: "Actual" }, { ...dte, street: "Otra" });
    const email = rows.find(row => row.key === "email");
    assert.equal(email.value, dte.l10n_cl_dte_email);
    assert.equal(email.selected, true);
    assert.equal(email.address, false);
    assert.equal(w.changes({ email: "ventas@example.test" }, dte).length, 0);
    assert.equal(w.changes({ email: false }, {}).length, 0);
    assert.equal(w.changes({ city: "SANTIAGO" }, { city: "Santiago" }).length, 0);
    assert.equal(w.changes({ city: "SANTIAGO" }, { city: "Talca" })[0].selected, false);
    const data = { vat: "76997485-7", name: "Original", street: false, l10n_cl_sii_taxpayer_type: false,
        country_id: false, l10n_cl_activity_description: "Anterior", email: "sin cambio" };
    const record = { data, isDirty: async () => true, update: patch => { applied = patch; } };
    const lookup = await mount(w.Lookup, w.document.body, { props: { record }, templates });
    const result = { source: "SII", choices: ["A", "B"],
        values: { name: "Nuevo", street: "Calle 1", country_id: [46, "Chile"],
            l10n_cl_sii_taxpayer_type: "1" } };
    const pending = lookup.lookup();
    await tick();
    assert.equal(sent[0], data.vat);
    assert.equal(sent[1], false);
    data.vat = "97004000-5";
    resolve(result);
    await pending;
    assert.equal(modal, undefined);
    await tick(); // OWL renders the enabled button on the next frame.
    record.isDirty = async () => { data.vat = "76997485-7"; };
    w.document.querySelector("button").click();
    await tick();
    assert.equal(data.vat, "76997485-7");
    resolve(result);
    await tick();
    const review = await mount(modal.component, w.document.body, {
        templates, props: { ...modal.props, close() {} },
    });
    assert.equal(applied, undefined);
    const name = w.document.querySelector("input");
    assert.equal(name.checked, false);
    assert.equal(w.document.querySelector('input[aria-label^="Tipo de contribuyente"]').checked, false);
    name.click();
    const select = w.document.querySelector("select");
    select.value = "B";
    select.dispatchEvent(new w.Event("change"));
    await tick();
    await review.confirm();
    assert.deepEqual(JSON.parse(JSON.stringify(applied)), {
        name: "Nuevo", street: "Calle 1", country_id: { id: 46, display_name: "Chile" },
        l10n_cl_activity_description: "B",
    });
    console.log("OK OWL · RUT actual, respuesta tardía, selección y actualización");
    w.close();
}
run().catch(error => { console.error(error); process.exit(1); });
