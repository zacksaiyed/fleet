// Copyright (c) 2026, XBarq Technologies and contributors
// For license information, please see license.txt

frappe.ui.form.on("Payment Transaction Upload", {
	setup(frm) {
		frm.set_query("receiving_account", "payment_entries", () => ({
			filters: {
				company: frm.doc.company, is_group: 0, account_type: ["in", ["Bank", "Cash"]]
			}
		}));
	},
	refresh(frm) {
		frm.set_df_property("file", "read_only", frm.doc.docstatus !== 0);
		frm._last_valid_file = frm.doc.file || "";
		if (frm.doc.docstatus === 0) {
			const grid = frm.fields_dict.payment_entries.grid;
			grid.add_custom_button(__("Split Payment"), () => split_payment_dialog(frm));
			grid.add_custom_button(__("Reset Split"), () => reset_split_payment(frm));
		} else if (frm.doc.docstatus === 1) {
			frm.add_custom_button(__("View Payment Entries"), () => frappe.set_route("List", "Payment Entry", { custom_payment_transaction_upload: frm.doc.name }));
		}
	},
	async file(frm) {
		if (frm.doc.docstatus !== 0 || frm._restoring_file) return;
		if (!frm.doc.file) {
			frm.clear_table("payment_entries");
			await frm.set_value({ imported_file_hash: "", imported_transaction_count: 0 });
			frm._last_valid_file = "";
			frm.refresh_field("payment_entries");
			frm.dirty();
			return;
		}
		const extension = frm.doc.file.split("?")[0].split(".").pop().toLowerCase();
		if (!["csv", "xlsx", "pdf", "png", "jpg", "jpeg"].includes(extension)) {
			frm._restoring_file = true;
			try { await frm.set_value("file", frm._last_valid_file || ""); }
			finally { frm._restoring_file = false; }
			frappe.throw(__("Please upload CSV, Excel, PDF or Image file."));
		}
		frm._last_valid_file = frm.doc.file;
		frappe.show_alert({ message: __("File attached. Save to import transactions."), indicator: "blue" });
	}
});
frappe.ui.form.on("Payment Transaction Details", {
	payment_entries_add(frm, cdt, cdn) {
		frappe.model.set_value(cdt, cdn, { transaction_date: frm.doc.date || frappe.datetime.get_today(), review_status: "Unidentified" });
	},
	customer(frm, cdt, cdn) {
		if (frm.doc.docstatus === 0) frappe.model.set_value(cdt, cdn, "review_status", locals[cdt][cdn].customer ? "Customer Matched" : "Unidentified");
	}
});
function get_selected_transaction(frm) {
	const selected = frm.get_selected().payment_entries || [];
	if (frm.doc.docstatus !== 0 || selected.length !== 1) frappe.throw(__("Select exactly one draft transaction."));
	const row = locals["Payment Transaction Details"][selected[0]];
	if (row.payment_entry) frappe.throw(__("Payment Entry already created."));
	return row;
}
async function split_payment_dialog(frm) {
	const row = get_selected_transaction(frm);
	if (!row.customer) frappe.throw(__("Select the parent Customer before splitting payment."));
	if (!row.receiving_account) frappe.throw(__("Select a Receiving Account on the transaction before splitting payment."));
	if (flt(row.amount) <= 0) frappe.throw(__("Enter a positive amount first."));
	const company_result = await frappe.db.get_value("Company", frm.doc.company, "default_currency");
	const company_currency = company_result.message?.default_currency;
	if (!company_currency) frappe.throw(__("Select a Company with a default currency."));
	const children = await frappe.db.get_list("Customer", {
		filters: { custom_parent_customer: row.customer },
		fields: ["name"],
		limit: 0
	});
	const allowed_customers = [row.customer, ...children.map(child => child.name)];
	const precision = cint(frappe.boot.sysdefaults.currency_precision || 2);
	const original = flt(row.amount, precision);
	let data = [{ amount: 0 }, { amount: 0 }];
	try { if (row.is_split_payment) data = JSON.parse(row.split_payment_details); } catch (e) { }
	if (!Array.isArray(data) || data.length < 2) data = [{ amount: 0 }, { amount: 0 }];
	if (data.some(item => item.company && item.company !== frm.doc.company)) {
		frappe.throw(__("This split uses different companies. Reset it before editing."));
	}
	if (data.some(item => item.receiving_account && item.receiving_account !== row.receiving_account)) {
		frappe.throw(__("This split uses a different receiving account. Reset it before editing."));
	}
	data = data.map(item => ({
		customer: item.customer || row.customer,
		receiving_account: item.receiving_account || row.receiving_account || frm.doc.receiving_account,
		receivable_account: item.receivable_account || "",
		sales_invoice: item.sales_invoice || "",
		amount: item.amount
	}));
	const customers_without_account = [...new Set(data.filter(item => item.customer && !item.receivable_account).map(item => item.customer))];
	const mapped_accounts = {};
	await Promise.all(customers_without_account.map(async customer => {
		mapped_accounts[customer] = await get_customer_receivable_account(customer, frm.doc.company);
	}));
	data.forEach(item => { if (!item.receivable_account) item.receivable_account = mapped_accounts[item.customer] || ""; });
	const dialog = new frappe.ui.Dialog({
		title: __("Split Payment"), size: "large", fields: [
			{ fieldname: "customer", label: __("Customer"), fieldtype: "Link", options: "Customer", default: row.customer, read_only: 1 },
			{ fieldname: "transaction_id", label: __("Transaction ID"), fieldtype: "Data", default: row.transaction_id, read_only: 1 },
			{ fieldname: "original_amount", label: __("Original Amount"), fieldtype: "Currency", default: original, read_only: 1 },
			{
				fieldname: "split_details", label: __("Split Amounts"), fieldtype: "Table", in_place_edit: true, data, fields: [
					{ fieldname: "customer", label: __("Customer"), fieldtype: "Link", options: "Customer", in_list_view: 1, columns: 2, reqd: 1,
						get_query: () => ({ filters: { name: ["in", allowed_customers] } }),
						async onchange() {
							const grid_row = this.grid_row;
							if (!grid_row) return;
							const customer = grid_row.doc.customer;
							grid_row.doc.receivable_account = "";
							grid_row.doc.sales_invoice = "";
							grid_row.refresh();
							if (!customer) return;
							const account = await get_customer_receivable_account(customer, frm.doc.company);
							if (grid_row.doc.customer !== customer) return;
							grid_row.doc.receivable_account = account || "";
							grid_row.refresh();
							if (!account) frappe.show_alert({ message: __("No receivable account is linked to {0} for this company.", [customer]), indicator: "orange" });
						} },
					{ fieldname: "receivable_account", label: __("Receivable Account"), fieldtype: "Link", options: "Account", in_list_view: 1, columns: 2, reqd: 1,
						get_query: () => ({ filters: { company: frm.doc.company, account_type: "Receivable", is_group: 0, disabled: 0 } }),
						onchange() { if (this.grid_row) { this.grid_row.doc.sales_invoice = ""; this.grid_row.refresh(); } } },
					{ fieldname: "sales_invoice", label: __("Outstanding Invoice"), fieldtype: "Link", options: "Sales Invoice", in_list_view: 1, columns: 2,
						get_query(doc) { return { filters: { customer: doc?.customer || "", company: frm.doc.company, currency: company_currency, debit_to: doc?.receivable_account || "", docstatus: 1, outstanding_amount: [">", 0] } }; } },
					{ fieldname: "amount", label: __("Amount"), fieldtype: "Currency", in_list_view: 1, columns: 2, reqd: 1, onchange() { update_totals(); } }
				]
			},
			{ fieldname: "total_split_amount", label: __("Total Split Amount"), fieldtype: "Currency", read_only: 1 },
			{ fieldname: "remaining_amount", label: __("Remaining Amount"), fieldtype: "Currency", read_only: 1 }
		], primary_action_label: __("Apply Split"), async primary_action() {
			const details = dialog.fields_dict.split_details.grid.get_data().map(item => ({ customer: item.customer, receivable_account: item.receivable_account, sales_invoice: item.sales_invoice || "", amount: flt(item.amount, precision) }));
			if (details.some(item => !item.customer)) frappe.throw(__("Select a Customer for every split row."));
			if (details.some(item => !item.receivable_account)) frappe.throw(__("Select a Receivable Account for every split row."));
			if (details.length < 2 || details.some(item => item.amount <= 0)) frappe.throw(__("Enter at least two positive split amounts."));
			if (flt(details.reduce((sum, item) => sum + item.amount, 0), precision) !== original) frappe.throw(__("Total Split Amount must equal Original Amount."));
			await frappe.model.set_value(row.doctype, row.name, { is_split_payment: 1, split_payment_details: JSON.stringify(details), split_amount_summary: details.map(item => `${format_currency(item.amount)} (${item.customer})`).join(" + ") });
			frm.refresh_field("payment_entries"); frm.dirty(); dialog.hide();
		}
	});
	function update_totals() {
		const total = flt(dialog.fields_dict.split_details.grid.get_data().reduce((sum, item) => sum + flt(item.amount, precision), 0), precision);
		dialog.set_value("total_split_amount", total);
		dialog.set_value("remaining_amount", flt(original - total, precision));
	}
	dialog.show(); update_totals();
	dialog.fields_dict.split_details.grid.wrapper.on("change input", "input", update_totals).on("click", ".grid-add-row, .grid-remove-rows, .grid-delete-row", () => setTimeout(update_totals, 100));
}
async function get_customer_receivable_account(customer, company) {
	const result = await frappe.call({ method: "frappe.client.get", args: { doctype: "Customer", name: customer } });
	return (result.message?.accounts || []).find(account => account.company === company)?.account || "";
}
function reset_split_payment(frm) {
	const row = get_selected_transaction(frm);
	if (!row.is_split_payment) frappe.throw(__("Selected transaction is not split."));
	frappe.confirm(__("Reset selected split payment?"), async () => {
		await frappe.model.set_value(row.doctype, row.name, { is_split_payment: 0, split_payment_details: "", split_amount_summary: "" });
		frm.refresh_field("payment_entries"); frm.dirty();
	});
}
