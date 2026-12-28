frappe.provide("fleet.import_purchase");

fleet.import_purchase.open = async function (frm) {
    if (!frm.doc.import_file) {
        frappe.msgprint(__("Upload a CSV or Excel file before adding a purchase entry."));
        return;
    }
    if (frm.is_new() || frm.is_dirty()) await frm.save();
    const { message: context } = await frappe.call({
        method: "fleet.api.import_purchase.get_purchase_context",
        type: "POST",
        args: { data_import: frm.doc.name },
        freeze: true,
        freeze_message: __("Reading imported item quantity...")
    });
    if (context.purchase_invoice) {
        frappe.set_route("Form", "Purchase Invoice", context.purchase_invoice);
        return;
    }
    const dialog = new frappe.ui.Dialog({
        title: __("Add Purchase Entry"),
        size: "large",
        fields: get_import_purchase_fields(context),
        primary_action_label: __("Create Draft Purchase Invoice"),
        primary_action: async (values) => {
            dialog.get_primary_btn().prop("disabled", true);
            try {
                const { message } = await frappe.call({
                    method: "fleet.api.import_purchase.create_purchase_entry",
                    args: {
                        data_import: frm.doc.name,
                        company: values.company,
                        supplier: values.supplier,
                        posting_date: values.posting_date,
                        due_date: values.due_date,
                        bill_no: values.bill_no,
                        bill_date: values.bill_date,
                        naming_series: values.naming_series,
                        expected_qty: values.qty,
                        rate: values.rate,
                        credit_to: values.credit_to,
                        expense_account: values.expense_account,
                        cost_center: values.cost_center
                    },
                    freeze: true,
                    freeze_message: __("Creating draft Purchase Invoice...")
                });
                dialog.hide();
                await frm.reload_doc();
                frappe.set_route("Form", "Purchase Invoice", message.name);
            } finally {
                dialog.get_primary_btn().prop("disabled", false);
            }
        }
    });
    let request_id = 0;
    const refresh_defaults = async () => {
        const company = dialog.get_value("company");
        const supplier = dialog.get_value("supplier");
        const current_request = ++request_id;
        if (!company) return;
        dialog.get_primary_btn().prop("disabled", true);
        try {
            const { message } = await frappe.call({
                method: "fleet.api.import_purchase.get_purchase_context",
                type: "POST",
                args: { data_import: frm.doc.name, company, supplier }
            });
            if (current_request !== request_id) return;
            await dialog.set_values({
                currency: message.currency,
                credit_to: message.credit_to || "",
                expense_account: message.expense_account || "",
                cost_center: message.cost_center || "",
                amount: flt(dialog.get_value("qty")) * flt(dialog.get_value("rate"))
            });
        } finally {
            if (current_request === request_id) dialog.get_primary_btn().prop("disabled", false);
        }
    };
    for (const [fieldname, filters] of [
        ["credit_to", { account_type: "Payable" }],
        ["expense_account", { root_type: "Expense" }]
    ]) {
        dialog.fields_dict[fieldname].get_query = () => ({
            filters: { company: dialog.get_value("company"), is_group: 0, disabled: 0, ...filters }
        });
    }
    dialog.fields_dict.cost_center.get_query = () => ({
        filters: { company: dialog.get_value("company"), is_group: 0, disabled: 0 }
    });
    dialog.fields_dict.company.df.onchange = refresh_defaults;
    dialog.fields_dict.supplier.df.onchange = refresh_defaults;
    const update_amount = () => dialog.set_value(
        "amount", flt(dialog.get_value("qty")) * flt(dialog.get_value("rate"))
    );
    dialog.fields_dict.rate.df.onchange = update_amount;
    dialog.fields_dict.qty.df.onchange = update_amount;
    dialog.show();
};

function get_import_purchase_fields(context) {
    const series = (context.naming_series || "").split("\n").filter(Boolean);
    return [
        { fieldname: "company", fieldtype: "Link", options: "Company", label: __("Company"), reqd: 1, default: context.company },
        { fieldname: "supplier", fieldtype: "Link", options: "Supplier", label: __("Supplier"), reqd: 1 },
        { fieldname: "naming_series", fieldtype: "Select", options: series, label: __("Naming Series"), reqd: 1, default: series[0] },
        { fieldtype: "Column Break" },
        { fieldname: "posting_date", fieldtype: "Date", label: __("Posting Date"), reqd: 1, default: context.posting_date },
        { fieldname: "due_date", fieldtype: "Date", label: __("Due Date") },
        { fieldname: "currency", fieldtype: "Link", options: "Currency", label: __("Currency"), read_only: 1, default: context.currency },
        { fieldtype: "Section Break", label: __("Supplier Invoice") },
        { fieldname: "bill_no", fieldtype: "Data", label: __("Supplier Invoice Number") },
        { fieldtype: "Column Break" },
        { fieldname: "bill_date", fieldtype: "Date", label: __("Supplier Invoice Date") },
        { fieldtype: "Section Break", label: __("Imported Items") },
        { fieldname: "item_code", fieldtype: "Link", options: "Item", label: __("Service Item"), read_only: 1, default: context.item_code },
        { fieldname: "qty", fieldtype: "Float", label: __("Quantity"), reqd: 1, read_only: 1, default: context.qty, description: __("One unit per Item record in the uploaded file.") },
        { fieldtype: "Column Break" },
        { fieldname: "rate", fieldtype: "Currency", options: "currency", label: __("Unit Price"), reqd: 1, default: 0 },
        { fieldname: "amount", fieldtype: "Currency", options: "currency", label: __("Amount"), read_only: 1, default: 0 },
        { fieldtype: "Section Break", label: __("Accounting") },
        { fieldname: "credit_to", fieldtype: "Link", options: "Account", label: __("Credit To (Payable Account)"), reqd: 1, default: context.credit_to },
        { fieldname: "expense_account", fieldtype: "Link", options: "Account", label: __("Expense Account"), reqd: 1, default: context.expense_account },
        { fieldname: "cost_center", fieldtype: "Link", options: "Cost Center", label: __("Cost Center"), reqd: 1, default: context.cost_center },
    ];
}
