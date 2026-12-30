const fleet_item_import_fields = [
    "custom_item_type",
    "custom_brand",
    "custom_sim_type",
    "custom_linked_device",
    "custom_country_code"
];

frappe.ui.form.on("Data Import", {
    setup(frm) {
        frm.set_query("custom_item_type", () => ({ filters: { is_group: 0 } }));
        frm.set_query("custom_brand", () => ({
            filters: { custom_item_type: frm.doc.custom_item_type }
        }));
        frm.set_query("custom_linked_device", () => ({
            filters: { is_group: 0, custom_is_installation: 1, custom_is_subscription: 1 }
        }));
    },

    refresh(frm) {
        const started = frm.import_in_progress || ["Success", "Partial Success"].includes(frm.doc.status);
        for (const field of fleet_item_import_fields) {
            frm.set_df_property(field, "read_only", Boolean(started));
        }
        update_fleet_purchase_action(frm);
    },

    import_type: update_fleet_purchase_action,

    reference_doctype(frm) {
        update_fleet_purchase_action(frm);
        if (frm.doc.reference_doctype !== "Item") {
            return frm.set_value({
                custom_item_type: "",
                custom_brand: "",
                custom_sim_type: "",
                custom_linked_device: "",
                custom_country_code: ""
            });
        }
    },

    custom_sim_type(frm) {
        if (frm.doc.custom_sim_type !== "IOT") {
            return frm.set_value("custom_linked_device", "");
        }
    },

    custom_item_type(frm) {
        const values = { custom_brand: "" };
        if (frm.doc.custom_item_type !== "SIM") {
            Object.assign(values, { custom_sim_type: "", custom_country_code: "", custom_linked_device: "" });
        }
        return frm.set_value(values);
    }
});

function update_fleet_purchase_action(frm) {
    const label = frm.doc.custom_purchase_invoice ? __("Open Purchase Invoice") : __("Add Purchase Entry");
    frm.remove_custom_button(label);
    if (frm.doc.reference_doctype !== "Item" || frm.doc.import_type !== "Insert New Records") return;
    if (!frappe.model.can_create("Purchase Invoice")) return;
    frm.add_custom_button(label, async () => {
        await frappe.require("/assets/fleet/js/import_purchase.js");
        await fleet.import_purchase.open(frm);
    });
}
