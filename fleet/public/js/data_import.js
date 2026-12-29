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
        return install_fleet_import_wizard();
    },

    async render_custom_ui(frm) {
        await install_fleet_import_wizard();
        const wizard = frm._data_import_wizard;
        if (!wizard || wizard instanceof frappe.ui.FleetDataImportWizard) return;
        const wrapper = wizard.wrapper;
        wizard.unmount();
        frm._data_import_wizard = new frappe.ui.FleetDataImportWizard({ wrapper, frm });
    },

    reference_doctype(frm) {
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

async function install_fleet_import_wizard() {
    await frappe.require("data_import_wizard.bundle.js");
    if (frappe.ui.FleetDataImportWizard) return;

    frappe.ui.FleetDataImportWizard = class extends frappe.ui.DataImportWizard {
        mount_config($content) {
            super.mount_config($content);
            const frm = this.frm;
            if (frm.doc.reference_doctype !== "Item" || frm.doc.import_type !== "Insert New Records") {
                return;
            }
            const $defaults = $('<div class="fleet-item-import-defaults mt-4"></div>');
            const $header = $('<div class="flex items-center justify-between gap-4 mb-4"></div>')
                .appendTo($defaults);
            $('<h3 class="text-base-semibold m-0"></h3>').text(__("Item defaults")).appendTo($header);
            if (frappe.model.can_create("Purchase Invoice")) {
                $header.append(frappe.ui.button({
                    label: frm.doc.custom_purchase_invoice ? __("Open Purchase Invoice") : __("Add Purchase Entry"),
                    variant: "outline",
                    onclick: async () => {
                        await frappe.require("/assets/fleet/js/import_purchase.js");
                        await fleet.import_purchase.open(frm);
                    }
                }));
            }
            const $grid = $('<div class="diw-config-grid grid items-start w-full gap-5"></div>')
                .appendTo($defaults);
            const $main = $('<div class="diw-config-column w-full min-w-0"></div>').appendTo($grid);
            const $sim = $('<div class="diw-config-column w-full min-w-0"></div>').appendTo($grid);
            for (const fieldname of fleet_item_import_fields) {
                const $column = ["custom_item_type", "custom_brand"].includes(fieldname) ? $main : $sim;
                frm.set_df_property(fieldname, "read_only", Boolean(frm.has_import_started?.()));
                this.reparent_field($column, fieldname);
            }
            $content.find(".diw-config-section").append($defaults);
            frm.layout.refresh_dependency();
        }

        detach_reparented_fields() {
            // Preserve the original Link/Select controls when the wizard changes steps.
            for (const fieldname of fleet_item_import_fields) {
                this.frm.fields_dict?.[fieldname]?.$wrapper?.detach();
            }
            super.detach_reparented_fields();
        }
    };
    frappe.ui.DataImportWizard = frappe.ui.FleetDataImportWizard;
}
