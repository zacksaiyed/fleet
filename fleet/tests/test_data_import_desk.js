const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { test } = require("node:test");

function setup(allowed = true) {
    const buttons = new Map();
    const events = {};
    const loaded = [];
    const frm = {
        doc: { reference_doctype: "Item", import_type: "Insert New Records", status: "Pending" },
        set_query() {},
        set_df_property() {},
        add_custom_button: (label, action) => buttons.set(label, action),
        remove_custom_button: label => buttons.delete(label),
    };
    const frappe = {
        model: { can_create: () => allowed },
        ui: { form: { on: (doctype, handlers) => Object.assign(events, handlers) } },
        require: async asset => loaded.push(asset),
    };
    const source = fs.readFileSync(path.join(__dirname, "../public/js/data_import.js"), "utf8");
    const fleet = { import_purchase: { open: form => assert.equal(form, frm) } };
    vm.runInNewContext(source, { frappe, fleet, __: label => label });
    events.setup(frm);
    events.refresh(frm);
    return { frm, buttons, events, loaded };
}

test("Item import uses a Frappe 15 button and loads the purchase dialog only on click", async () => {
    const { frm, buttons, events, loaded } = setup();
    assert.deepEqual(loaded, []);
    await buttons.get("Add Purchase Entry")();
    assert.deepEqual(loaded, ["/assets/fleet/js/import_purchase.js"]);
    frm.doc.import_type = "Update Existing Records";
    events.import_type(frm);
    assert.equal(buttons.size, 0);
});

test("the purchase action requires create permission", () => {
    assert.equal(setup(false).buttons.size, 0);
});
