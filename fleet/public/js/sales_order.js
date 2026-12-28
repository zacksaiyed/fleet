frappe.ui.form.on("Sales Order", {
	async before_save(frm) {
		let setup, refresh;
		do {
			setup = frm.__fleet_advance_setup;
			refresh = frm.__fleet_advance_refresh;
			await Promise.all([setup, refresh]);
		} while (setup !== frm.__fleet_advance_setup || refresh !== frm.__fleet_advance_refresh);
	},
	refresh(frm) {
		update_get_vehicles_button(frm);
	},
	customer(frm) {
		update_get_vehicles_button(frm);
		return populate_advance_defaults(frm);
	},
	custom_is_advance_payment(frm) {
		update_get_vehicles_button(frm);
		return prepare_advance_charges(frm, populate_advance_defaults);
	},
	custom_billing_start_date(frm) {
		return prepare_advance_charges(frm, update_advance_period);
	},
	custom_advance_months(frm) {
		return prepare_advance_charges(frm, update_advance_period);
	},
});

function prepare_advance_charges(frm, update) {
	const setup = Promise.resolve().then(() => update(frm)).then(() => get_table_subscription_charges(frm));
	frm.__fleet_advance_setup = setup;
	return setup;
}

async function populate_advance_defaults(frm) {
	frm.__advance_defaults_run = (frm.__advance_defaults_run || 0) + 1;
	if (!frm.doc.custom_is_advance_payment || !frm.doc.customer || frm.doc.docstatus !== 0) return;
	const vehicles = [...new Set((frm.doc.items || []).map(row => row.custom_vehicle).filter(Boolean))];
	frm.clear_table("custom_advance_vehicle_details");
	for (const vehicle of vehicles) {
		frm.add_child("custom_advance_vehicle_details", {
			vehicle, customer: frm.doc.customer, advance_months: Number(frm.doc.custom_advance_months) || 1,
		});
	}
	frm.refresh_field("custom_advance_vehicle_details");
	if (vehicles.length) {
		const customer = frm.doc.customer;
		const run = frm.__advance_defaults_run;
		const response = await frappe.call({
			method: "fleet.api.sales_order_advance.get_advance_start_date", type: "POST",
			args: { customer, vehicles: JSON.stringify(vehicles) },
		});
		if (run !== frm.__advance_defaults_run || customer !== frm.doc.customer || !frm.doc.custom_is_advance_payment) return;
		await frm.set_value("custom_billing_start_date", response.message.slice(0, 7) + "-01");
	}
	await update_advance_period(frm);
}

function get_table_subscription_charges(frm) {
	const previous = frm.__fleet_advance_refresh || Promise.resolve();
	const refresh = previous.catch(() => {}).then(() => refresh_advance_charges(frm));
	frm.__fleet_advance_refresh = refresh;
	return refresh;
}

async function refresh_advance_charges(frm) {
	if (frm.__fleet_refreshing_subscription || frm.__fleet_selecting_vehicles || !frm.doc.custom_is_advance_payment || frm.doc.docstatus !== 0) return;
	const vehicles = [...new Set((frm.doc.custom_advance_vehicle_details || []).map(row => row.vehicle).filter(Boolean))];
	if (!vehicles.length || !frm.doc.custom_billing_start_date || !frm.doc.customer || !frm.doc.company || !frm.doc.currency) return;
	const months = Number(frm.doc.custom_advance_months);
	if (!Number.isInteger(months) || months < 1 || months > 12) return;
	const args = {
		customer: frm.doc.customer, company: frm.doc.company, currency: frm.doc.currency,
		transaction_date: frm.doc.transaction_date, from_date: frm.doc.custom_billing_start_date,
		months, vehicles: JSON.stringify(vehicles), sales_order: frm.is_new() ? null : frm.doc.name,
	};
	frm.__fleet_refreshing_subscription = true;
	try {
		const response = await frappe.call({
			method: "fleet.api.sales_order_advance.get_advance_items", type: "POST", args,
			freeze: true, freeze_message: __("Getting subscription charges..."),
		});
		if (frm.doc.docstatus !== 0 || frm.doc.company !== args.company || frm.doc.currency !== args.currency ||
			frm.doc.transaction_date !== args.transaction_date || frm.doc.customer !== args.customer || frm.doc.custom_billing_start_date !== args.from_date ||
			Number(frm.doc.custom_advance_months) !== months || !frm.doc.custom_is_advance_payment) return;
		const retained = (frm.doc.items || []).filter(row => !row.custom_is_subscription && !row.custom_is_installation);
		frm.doc.items = retained;
		retained.forEach((row, index) => { row.idx = index + 1; });
		frm.__fleet_adding_charges = true;
		try {
			await add_installation_items(frm, response.message || []);
		} finally { frm.__fleet_adding_charges = false; }
		for (const row of frm.doc.custom_advance_vehicle_details || []) row.advance_months = months;
		frm.refresh_field("custom_advance_vehicle_details");
		frm.dirty();
	} finally { frm.__fleet_refreshing_subscription = false; }
}


function update_advance_period(frm) {
	if (!frm.doc.custom_is_advance_payment) return;
	const months = Number(frm.doc.custom_advance_months);
	if (!frm.doc.custom_billing_start_date || !Number.isInteger(months) || months < 1 || months > 12) {
		return frm.set_value("custom_billing_end_date", null);
	}
	return frm.set_value("custom_billing_end_date", frappe.datetime.add_days(
		frappe.datetime.add_months(frm.doc.custom_billing_start_date, months), -1
	));
}

function update_get_vehicles_button(frm) {
	frm.remove_custom_button(__("Get Vehicles"));
	frm.remove_custom_button(__("Get Subscription Charges"));
	if (frm.doc.docstatus === 0 && frm.doc.custom_is_advance_payment && frm.doc.customer) {
		frm.add_custom_button(__("Get Subscription Charges"), () => get_table_subscription_charges(frm));
	}
	if (frm.doc.docstatus !== 0 || !frm.perm[0]?.write || !frm.doc.customer) return;
	frm.add_custom_button(__("Get Vehicles"), () => select_installation_vehicles(frm));
}

function select_installation_vehicles(frm) {
	if (!frm.doc.customer || !frm.doc.company || !frm.doc.currency || !frm.doc.transaction_date) {
		frappe.msgprint(__("Set Customer, Company, Currency and Date before getting vehicles."));
		return;
	}
	const context = {
		customer: frm.doc.customer,
		company: frm.doc.company,
		currency: frm.doc.currency,
		transaction_date: frm.doc.transaction_date,
	};
	const advance = Boolean(frm.doc.custom_is_advance_payment);
	let loading = false;
	const dialog = new frappe.ui.form.MultiSelectDialog({
		doctype: "Vehicle",
		target: frm,
		setters: { custom_customer: context.customer },
		read_only_setters: ["custom_customer"],
		get_query: () => ({ filters: { custom_customer: context.customer } }),
		async action(vehicles) {
			if (!vehicles.length || loading) return;
			loading = true;
			try {
				let from_date = frm.doc.custom_billing_start_date;
				let months = Number(frm.doc.custom_advance_months);
				if (advance) {
					const period = await select_advance_period(frm, vehicles, context.customer);
					if (!period) return;
					if (Object.keys(context).some(key => frm.doc[key] !== context[key]) ||
						!frm.doc.custom_is_advance_payment || frm.doc.docstatus !== 0 ||
						from_date !== frm.doc.custom_billing_start_date || months !== Number(frm.doc.custom_advance_months)) {
						frappe.msgprint(__("Sales Order details changed. Please select the vehicles again."));
						return;
					}
					from_date = period.from_date;
					months = Number(period.months);
					frm.__fleet_selecting_vehicles = true;
					try {
						await frm.set_value({ custom_billing_start_date: from_date, custom_advance_months: months });
					} finally { frm.__fleet_selecting_vehicles = false; }
				}
				const response = await frappe.call({
					method: advance ? "fleet.api.sales_order_advance.get_advance_items" : "fleet.api.sales_order.get_vehicle_installation_items",
					args: {
						...context, vehicles: JSON.stringify(vehicles),
						sales_order: frm.is_new() ? null : frm.doc.name,
						...(advance ? { from_date, months } : {}),
					},
					freeze: true,
					freeze_message: __("Getting vehicle charges..."),
				});
				if (frm.doc.docstatus !== 0 || Object.keys(context).some(key => frm.doc[key] !== context[key]) ||
					advance !== Boolean(frm.doc.custom_is_advance_payment) ||
					(advance && (from_date !== frm.doc.custom_billing_start_date || months !== Number(frm.doc.custom_advance_months)))) {
					frappe.msgprint(__("Sales Order details changed. Please select the vehicles again."));
					return;
				}
				frm.__fleet_adding_charges = true;
				try {
					await add_installation_items(frm, response.message || []);
				} finally {
					frm.__fleet_adding_charges = false;
				}
				dialog.dialog.hide();
			} finally {
				loading = false;
			}
		},
	});
}

async function select_advance_period(frm, vehicles, customer) {
	const response = await frappe.call({
		method: "fleet.api.sales_order_advance.get_advance_start_date",
		type: "POST",
		args: { customer, vehicles: JSON.stringify(vehicles) },
	});
	return new Promise(resolve => {
		const dialog = new frappe.ui.Dialog({
			title: __("Advance Subscription"),
			fields: [
				{
					fieldname: "from_date", label: __("Subscription Start Date"), fieldtype: "Date", reqd: 1,
					default: response.message.slice(0, 7) + "-01",
					description: __("First installation: {0}. Start Date defaults to the first day of the month and can be edited.",
						[frappe.datetime.str_to_user(response.message)]),
				},
				{
					fieldname: "months", label: __("Subscription Months"), fieldtype: "Int", reqd: 1,
					default: Number(frm.doc.custom_advance_months) || 1,
				},
			],
			primary_action_label: __("Get Charges"),
			primary_action(values) {
				if (!Number.isInteger(Number(values.months)) || values.months < 1 || values.months > 12) {
					frappe.msgprint(__("Set Subscription Months between 1 and 12."));
					return;
				}
				resolve(values);
				dialog.hide();
			},
		});
		dialog.$wrapper.on("hidden.bs.modal", () => resolve(null));
		dialog.show();
	});
}

async function add_installation_items(frm, items) {
	let added = 0;
	if (items.length && frm.doc.items?.length === 1) {
		const row = frm.doc.items[0];
		if (row.__islocal && !row.item_code && !row.item_name && !row.description) frm.clear_table("items");
	}
	for (const item of items) {
		if ((frm.doc.items || []).some(row => row.custom_vehicle === item.custom_vehicle && row.item_code === item.item_code &&
			Boolean(row.custom_is_installation) === Boolean(item.custom_is_installation) &&
			Boolean(row.custom_is_subscription) === Boolean(item.custom_is_subscription) &&
			(item.custom_is_installation || (row.custom_billing_month || "") === (item.custom_billing_month || "")))) {
			continue;
		}
		const row = frm.add_child("items");
		await frappe.model.set_value(row.doctype, row.name, "item_code", item.item_code);
		await frappe.model.set_value(row.doctype, row.name, {
			...item,
			delivery_date: frm.doc.delivery_date || frm.doc.transaction_date,
		});
		if (item.custom_final_rate != null) {
			await frappe.model.set_value(row.doctype, row.name, "price_list_rate", item.custom_original_rate);
			await frappe.model.set_value(row.doctype, row.name, {
				discount_percentage: 0, discount_amount: 0, rate: item.custom_final_rate,
			});
		}
		added++;
	}
	frm.refresh_field("items");
	if (frm.doc.custom_is_advance_payment) {
		const existing = new Set((frm.doc.custom_advance_vehicle_details || []).map(row => row.vehicle));
		for (const item of items) {
			if (!item.custom_vehicle || existing.has(item.custom_vehicle)) continue;
			frm.add_child("custom_advance_vehicle_details", {
				vehicle: item.custom_vehicle, customer: frm.doc.customer,
				advance_months: Number(frm.doc.custom_advance_months) || 1,
			});
			existing.add(item.custom_vehicle);
		}
		frm.refresh_field("custom_advance_vehicle_details");
	}
	await frm.cscript.calculate_taxes_and_totals();
	if (!added) frappe.msgprint(__("No new vehicle charges found. Installation charges already in a Sales Order or invoice are excluded."));
}

frappe.ui.form.on("Sales Order Item", {
	async custom_billing_decision(frm, cdt, cdn) {
		if (frm.__fleet_adding_charges) return;
		const row = frappe.get_doc(cdt, cdn);
		const waived = ["Waived", "Non Chargeable", "Under Warranty"].includes(row.custom_billing_decision);
		if (!waived && row.custom_billing_decision !== "Chargeable") return;
		const original_rate = flt(row.custom_original_rate) || flt(row.rate);
		await frappe.model.set_value(cdt, cdn, {
			custom_original_rate: original_rate,
			custom_waived: waived ? 1 : 0,
			custom_final_rate: waived ? 0 : original_rate,
			rate: waived ? 0 : original_rate,
		});
	},
	custom_waived(frm, cdt, cdn) {
		if (frm.__fleet_adding_charges) return;
		const row = frappe.get_doc(cdt, cdn);
		if (!row.custom_is_installation && !row.custom_is_subscription) return;
		const decision = row.custom_waived ? "Waived" : "Chargeable";
		if (row.custom_waived && ["Under Warranty", "Non Chargeable"].includes(row.custom_billing_decision)) return;
		return frappe.model.set_value(cdt, cdn, "custom_billing_decision", decision);
	},
	async custom_final_rate(frm, cdt, cdn) {
		if (frm.__fleet_adding_charges) return;
		if (frm.__fleet_adding_charges) return;
		const row = frappe.get_doc(cdt, cdn);
		if (!row.custom_is_installation && !row.custom_is_subscription) return;
		const waived = row.custom_waived || ["Waived", "Non Chargeable", "Under Warranty"].includes(row.custom_billing_decision);
		await frappe.model.set_value(cdt, cdn, "rate", waived ? 0 : flt(row.custom_final_rate));
	},
	rate(frm, cdt, cdn) {
		if (frm.__fleet_adding_charges) return;
		const row = frappe.get_doc(cdt, cdn);
		if (!row.custom_is_installation && !row.custom_is_subscription) return;
		return frappe.model.set_value(cdt, cdn, "custom_final_rate", flt(row.rate));
	},
});
