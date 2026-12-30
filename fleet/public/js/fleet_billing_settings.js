// Copyright (c) 2026, XBarq Technologies and contributors
// For license information, please see license.txt

frappe.ui.form.on("Fleet Billing Settings", {
    setup(frm) {
        frm.set_query("item_group", "subscription_rates", () => ({
            filters: { is_group: 0, custom_is_subscription: 1 },
        }));
    },
    async refresh(frm) {
        for (const row of frm.doc.item_type_billing_rules || []) {
            if (!row.item_type) continue;
            const { message: group } = await frappe.db.get_value("Item Group", row.item_type, [
                "custom_is_installation", "custom_is_subscription",
            ]);
            if (!group) continue;
            for (const [field, source] of [
                ["installation_charge", "custom_is_installation"],
                ["subscription_charge", "custom_is_subscription"],
            ]) {
                if (cint(row[field]) !== cint(group[source])) {
                    await frappe.model.set_value(row.doctype, row.name, field, cint(group[source]));
                }
            }
        }
    },
});
