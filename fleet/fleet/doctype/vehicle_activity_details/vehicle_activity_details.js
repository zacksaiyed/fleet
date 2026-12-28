// Copyright (c) 2026, XBarq Technologies and contributors
// For license information, please see license.txt

frappe.ui.form.on("Vehicle Activity Details", {
	setup(frm) {
		frm.set_query("gps_item", () => ({
			query: "fleet.fleet.doctype.vehicle_activity_details.vehicle_activity_details.get_vehicle_items",
			filters: { vehicle: frm.doc.vehicle, customer: frm.doc.customer, item_type: "GPS Device" },
		}));
		frm.set_query("vehicle", () => ({
			filters: frm.doc.customer
				? { custom_customer: frm.doc.customer }
				: { name: ["in", []] },
		}));
		frm.set_query("item", () => ({
			query: "fleet.fleet.doctype.vehicle_activity_details.vehicle_activity_details.get_vehicle_items",
			filters: {
				vehicle: frm.doc.vehicle,
				customer: frm.doc.customer,
			},
		}));
	},

	customer(frm) {
		if (frm.doc.item) {
			frm.set_value("item", null);
		}
		if (frm.doc.vehicle) {
			frm.set_value("vehicle", null);
		}
	},

	vehicle(frm) {
		frm.set_value("gps_item", null);
		frm.set_value("classification", "");
		if (frm.doc.item) {
			frm.set_value("item", null);
		}
	},

	async item(frm) {
		const item = frm.doc.item;
		if (!item) {
			frm.set_value("classification", "");
			return;
		}
		const { message } = await frappe.db.get_value("Item", item, "custom_sim_type");
		if (frm.doc.item !== item) return;
		const sim_type = (message?.custom_sim_type || "").toUpperCase();
		frm.set_value("classification", { LOCAL: "Local", IOT: "CB", CB: "CB" }[sim_type] || "");
	},


});
