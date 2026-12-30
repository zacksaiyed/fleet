function update_conversion_requirements(frm) {
    const original = frm.original_customer_classification;
    const classification_changed = original && frm.doc.custom_customer_classification !== original;
    const company_changed = frm.original_billing_company &&
        frm.doc.custom_billing_company !== frm.original_billing_company;
    const required = !frm.is_new() && Boolean(original && (classification_changed || company_changed));
    frm.toggle_reqd("custom_conversion_effective_date", required);
    frm.toggle_reqd("custom_conversion_reason", required);
}

frappe.ui.form.on("Customer", {
    setup(frm) {
        frm.set_query("item_group", "custom_subscription_rates", () => ({
            filters: { is_group: 0, custom_is_subscription: 1 },
        }));
    },
    refresh(frm) {
        update_subscription_rate_visibility(frm);
        for (const row of frm.doc.custom_customer_component_price || []) {
            row.__previous_price_currency = row.price_currency || "ZMW";
        }
        frm.original_customer_classification = frm.doc.custom_customer_classification;
        frm.original_billing_company = frm.doc.custom_billing_company;
        update_conversion_requirements(frm);
        frm.set_query("branch", "branches", function() {
            let customers = [frm.doc.name];
            if (frm.doc.custom_parent_customer) {
                customers.push(frm.doc.custom_parent_customer);
            }
            return {
                filters: {
                    customer: ["in", customers]
                }
            };
        });
        setup_invoice_generation_mode(frm);
        
       if (!frm.is_new()) {
            frm.add_custom_button(__("Create Vehicle Invoice"), function() {
                show_vehicle_invoice_dialog(frm);
            }, __("Actions"));
            
            frm.add_custom_button(__("Create Advance Invoice"), function() {
                show_advance_invoice_dialog(frm);
            }, __("Actions"));

            frm.add_custom_button(__('Vehicle Activities'), function() {
                frappe.route_options = {
                    "customer": frm.doc.name 
                };
                frappe.new_doc('Vehicle Activities');
            }).addClass('btn-danger text-white');
        }   

        frm.doc.__old_invoice_frequency = frm.doc.custom_invoice_frequency_months;
        frm.frequency_validated = false;
        frm.tpin_validated = false;

        // ====================================================
        // NAYA CODE: Vehicle Activity Pagination Setup
        // ====================================================
        if (!frm.is_new()) {
            frm.activity_page = 0; // Page number tracking
            frm.page_length = 20; // 100 records per page
            load_vehicle_activities(frm); // Table load karne ka function call
        }
    },
	//       if (!frm.is_new()) {
    //         load_vehicle_activities(frm); 
    //     }
    // },

    custom_customer_classification(frm) {
        update_conversion_requirements(frm);
    },

    custom_billing_company(frm) {
        update_conversion_requirements(frm);
    },

    before_save: function(frm) {
        let old_val = frm.doc.__old_invoice_frequency;
        let new_val = frm.doc.custom_invoice_frequency_months;
        let freq_changed = (old_val && new_val && old_val !== new_val);

        // STEP 1: Pehle Invoice Frequency Check Karein
        if (freq_changed && !frm.frequency_validated) {
            frappe.validated = false; // Save ko yahin rok dein

            frappe.confirm(
                `Change Invoice Frequency from <b>${old_val}</b> to <b>${new_val}</b> months?<br><br>This will affect upcoming automatic billing cycles.`,
                function() {
                    // YES Action
                    frm.frequency_validated = true;
                    frm.save(); // Ab dubara save trigger hoga jo Step 2 par jayega
                },
                function() {
                    // NO Action
                    frm.frequency_validated = false;
                    frappe.model.set_value(frm.doctype, frm.docname, 'custom_invoice_frequency_months', old_val);
                }
            );
            return; // Execution yahi rok dein taaki dono popup ek sath na khulein
        }

        // STEP 2: Uske baad TPIN Check Karein (Yeh tabhi chalega jab Step 1 clear ho jayega)
        if (frm.doc.custom_tpin && !frm.tpin_validated) {
            frappe.validated = false; // Save ko yahin rok dein
            
            frappe.call({
                method: "fleet.custom_py.billing.check_tpin_existence",
                args: {
                    tpin: frm.doc.custom_tpin,
                    docname: frm.doc.name,
                    doc_type: "Customer"
                },
                callback: function(r) {
                    if (r.message && r.message.exists) {
                        let existing = r.message;
                        let msg = `TPIN ${frm.doc.custom_tpin} already exists in ${existing.type} "${existing.name}"`;
                        if (existing.customer) {
                            msg += ` (linked to Customer: ${existing.customer})`;
                        }
                        msg += `. Do you still want to save?`;
                        
                        frappe.confirm(msg, function() {
                            frm.tpin_validated = true;
                            frm.save(); // TPIN confirm hone ke baad final save
                        }, function() {
                            frm.tpin_validated = false;
                        });
                    } else {
                        frm.tpin_validated = true;
                        frm.save(); // Bina problem ke direct save
                    }
                }
            });
            return; // Execution yahi rok dein
        }
    },
    
    custom_parent_customer(frm) {
        setup_invoice_generation_mode(frm);
    },
    
    custom_is_group(frm) {
        setup_invoice_generation_mode(frm);
    },
    
    custom_generate_pending_invoice(frm) {
        frappe.call({
            method: "fleet.custom_py.billing.generate_customer_invoice",
            args: {
                customer_id: frm.doc.name
            },
            freeze: true,
            freeze_message: __("Generating Invoices..."),
            callback: function(r) {
                if (r.message && r.message.status === "success") {
                    frappe.show_alert({
                        message: r.message.message,
                        indicator: "green"
                    });
                    frm.reload_doc();
                } else if (r.message && ["error", "info"].includes(r.message.status)) {
                    frappe.msgprint({
                        title: __("Billing Error"),
                        indicator: "red",
                        message: r.message.message
                    });
                }
            }
        });
    }
});

async function update_subscription_rate_visibility(frm) {
    const groups = await frappe.db.get_list("Item Group", {
        filters: { is_group: 0, custom_is_subscription: 1 }, fields: ["name"], limit: 1,
    });
    const visible = Boolean(groups.length || (frm.doc.custom_subscription_rates || []).length);
    frm.toggle_display("custom_subscription_rates", visible);
    frm.toggle_display("custom_section_break_blb58", visible);
}

frappe.ui.form.on("Customer Branch Details", {
    branches_add(frm) {
        setup_invoice_generation_mode(frm);
    },
    branches_remove(frm) {
        setup_invoice_generation_mode(frm);
    }
});

function setup_invoice_generation_mode(frm) {
    let is_parent = !frm.doc.custom_parent_customer;
    frm.toggle_display("custom_generate_pending_invoice", is_parent);
    frm.toggle_display("custom_invoice_generation_mode", true);
    
    let options = [];
    if (frm.doc.custom_is_group || frm.doc.custom_parent_customer) {
        options = ["", "Per Customer", "Per Branch"];
    } else {
        options = ["", "Per Branch"];
    }
    
    frm.set_df_property("custom_invoice_generation_mode", "options", options);
}

function show_vehicle_invoice_dialog(frm) {
    let customers = [frm.doc.name];
    
    // Fetch child customers if any
    let child_promise;
    if (frm.doc.custom_parent_customer) {
        child_promise = Promise.resolve([]);
    } else {
        child_promise = frappe.db.get_list("Customer", {
            filters: { custom_parent_customer: frm.doc.name },
            fields: ["name"]
        });
    }
    
    child_promise.then(child_customers => {
        if (child_customers && child_customers.length) {
            customers = customers.concat(child_customers.map(c => c.name));
        }
        
        frappe.model.with_doctype("Vehicle Invoice Detail", function() {
            frappe.call({
                method: "fleet.custom_py.billing.get_default_billing_start_date",
                args: { customer_id: frm.doc.name },
                callback: async function(r) {
                    let default_from_date = r.message || "";
                    let invoice_frequency = cint(frm.doc.custom_invoice_frequency_months) || 1;
                    if (frm.doc.custom_parent_customer) {
                        const parent = await frappe.db.get_value("Customer", frm.doc.custom_parent_customer, "custom_invoice_frequency_months");
                        invoice_frequency = cint(parent.message?.custom_invoice_frequency_months) || invoice_frequency;
                    }
                    let d;
                    function update_vehicle_invoice_end_date() {
                        if (!d || frm.doc.custom_ignore_billing_cycle) return;
                        const from_date = d.get_value("from_date");
                        if (!from_date) return;
                        const months = invoice_frequency;
                        const month = parseInt(from_date.slice(5, 7), 10);
                        const end_month = Math.min(Math.ceil(month / months) * months, 12);
                        const end_start = `${from_date.slice(0, 4)}-${String(end_month).padStart(2, "0")}-01`;
                        d.set_value("to_date", frappe.datetime.add_days(frappe.datetime.add_months(end_start, 1), -1));
                    }
                    
                    d = new frappe.ui.Dialog({
                        title: __("Create Vehicle Invoice"),
                        fields: [
                            {
                                label: __("Company"),
                                fieldname: "company",
                                fieldtype: "Link",
                                options: "Company",
                                default: frm.doc.custom_billing_company || frappe.defaults.get_user_default("Company"),
                                reqd: 1
                            },
                            {
                                label: __("Bill From Date"),
                                fieldname: "from_date",
                                fieldtype: "Date",
                                default: default_from_date,
                                onchange: update_vehicle_invoice_end_date,
                                reqd: 1
                            },
                            {
                                label: __("Bill To Date"),
                                fieldname: "to_date",
                                fieldtype: "Date",
                                reqd: 1
                            },
                            {
                                label: __("Select Vehicles"),
                                fieldname: "vehicles",
                                fieldtype: "Table",
                                options: "Vehicle Invoice Detail",
                                fields: [
                                    {
                                        fieldname: "vehicle",
                                        fieldtype: "Link",
                                        options: "Vehicle",
                                        label: __("Vehicle"),
                                        in_list_view: 1,
                                        reqd: 1,
                                        onchange() {
                                            let val = this.get_value();
                                            let doc = this.doc;
                                            let grid_row = this.grid_row;
                                            if (val && doc && grid_row) {
                                                frappe.db.get_value("Vehicle", val, ["custom_customer", "custom_branch", "custom_last_billed_upto_date"]).then(r => {
                                                    if (r && r.message) {
                                                        doc.customer = r.message.custom_customer || "";
                                                        doc.branch = r.message.custom_branch || "";
                                                        doc.last_billed_upto_date = r.message.custom_last_billed_upto_date || "";
                                                        
                                                        grid_row.refresh_field("customer");
                                                        grid_row.refresh_field("branch");
                                                        grid_row.refresh_field("last_billed_upto_date");
                                                    }
                                                });
                                            } else if (doc && grid_row) {
                                                doc.customer = "";
                                                doc.branch = "";
                                                doc.last_billed_upto_date = "";
                                                
                                                grid_row.refresh_field("customer");
                                                grid_row.refresh_field("branch");
                                                grid_row.refresh_field("last_billed_upto_date");
                                            }
                                        }
                                    },
                                    {
                                        fieldname: "customer",
                                        fieldtype: "Data",
                                        label: __("Customer"),
                                        in_list_view: 1,
                                        read_only: 1
                                    },
                                    {
                                        fieldname: "branch",
                                        fieldtype: "Data",
                                        label: __("Branch"),
                                        in_list_view: 1,
                                        read_only: 1
                                    },
                                    {
                                        fieldname: "last_billed_upto_date",
                                        fieldtype: "Date",
                                        label: __("Last Billed Upto Date"),
                                        in_list_view: 1,
                                        read_only: 1
                                    }
                                ],
                                reqd: 1
                            }
                        ],
                        primary_action_label: __("Generate Invoice"),
                        primary_action(values) {
                            d.hide();
                            let selected_vehicles = [];
                            if (values.vehicles && Array.isArray(values.vehicles)) {
                                selected_vehicles = values.vehicles.map(row => row.vehicle).filter(Boolean);
                            }
                            frappe.call({
                                method: "fleet.custom_py.billing.generate_customer_invoice",
                                args: {
                                    customer_id: frm.doc.name,
                                    company: values.company,
                                    from_date: values.from_date,
                                    to_date: values.to_date,
                                    vehicles: selected_vehicles,
                                    is_partial: 1
                                },
                                freeze: true,
                                freeze_message: __("Generating Invoice..."),
                                callback: function(r) {
                                    if (r.message && r.message.status === "success") {
                                        frappe.show_alert({
                                            message: r.message.message,
                                            indicator: "green"
                                        });
                                        frm.reload_doc();
                                    } else if (r.message && r.message.status === "error") {
                                        frappe.msgprint({
                                            title: __("Billing Error"),
                                            indicator: "red",
                                            message: r.message.message
                                        });
                                    }
                                }
                            });
                        }
                    });
                    update_vehicle_invoice_end_date();
                    
                    d.show();
                    setTimeout(() => {
                        d.fields_dict.vehicles.grid.get_field("vehicle").get_query = function() {
                            return {
                                filters: {
                                    custom_customer: ["in", customers]
                                }
                            };
                        };
                    }, 100);
                }
            });
        });
    });
}

function show_advance_invoice_dialog(frm) {
    function update_to_date() {
        const from_date = dialog.get_value("from_date");
        const months = Number(dialog.get_value("months"));
        if (!from_date || !Number.isInteger(months) || months < 1) {
            dialog.set_value("to_date", null);
            return;
        }
        const next_date = frappe.datetime.add_months(from_date, months);
        dialog.set_value("to_date", frappe.datetime.add_days(next_date, -1));
    }

    let dialog = new frappe.ui.Dialog({
                title: __("Create Advance Invoice"),
                size: "extra-large",
                fields: [
                    {
                        fieldname: "company",
                        fieldtype: "Link",
                        options: "Company",
                        label: __("Company"),
                        default: frm.doc.custom_billing_company || frappe.defaults.get_user_default("Company"),
                        reqd: 1
                    },
                    {
                        fieldname: "from_date",
                        fieldtype: "Date",
                        label: __("From Date"),
                        reqd: 1,
                        onchange: update_to_date
                    },
                    {
                        fieldname: "months",
                        fieldtype: "Int",
                        label: __("Months"),
                        default: 1,
                        reqd: 1,
                        onchange: update_to_date
                    },
                    {
                        fieldname: "to_date",
                        fieldtype: "Date",
                        label: __("To Date"),
                        reqd: 1
                    },
                    {
                        fieldname: "waive_subscription",
                        fieldtype: "Check",
                        label: __("Waive Subscription"),
                        default: 0
                    },
                    {
                        fieldname: "advance_vehicles",
                        fieldtype: "Table",
                        label: __("Advance Vehicle Details"),
                        options: "Vehicle Invoice Detail",
                        reqd: 1,
                        cannot_add_rows: false,
                        in_place_edit: true,
                        fields: [
                            {
                                fieldname: "vehicle",
                                fieldtype: "Link",
                                options: "Vehicle",
                                label: __("Vehicle"),
                                in_list_view: 1,
                                reqd: 1,
                                get_query() {
                                    return {
                                        query: "fleet.custom_py.advance_invoice.get_eligible_advance_vehicles",
                                        filters: {
                                            customer: frm.doc.name,
                                            from_date: dialog.get_value("from_date"),
                                            to_date: dialog.get_value("to_date")
                                        }
                                    };
                                }
                            }
                        ]
                    }
                ],
                primary_action_label: __("Create Advance Invoice"),
                primary_action(values) {
                    const months = Number(values.months);
                    if (!Number.isInteger(months) || months < 1) {
                        frappe.throw(__("Months must be a positive whole number."));
                    }
                    let rows = (values.advance_vehicles || []).map(row => ({
                        vehicle: row.vehicle
                    }));

                    frappe.call({
                        method: "fleet.custom_py.advance_invoice.create_advance_invoice",
                        type: "POST",
                        args: {
                            customer: frm.doc.name,
                            company: values.company,
                            from_date: values.from_date,
                            to_date: values.to_date,
                            waive_subscription: values.waive_subscription,
                            vehicle_rows: rows
                        },
                        freeze: true,
                        freeze_message: __("Creating Advance Invoice..."),
                        callback(r) {
                            if (!r.message) return;

                            dialog.hide();
                            if (r.message.name) {
                                frappe.set_route("Form", "Sales Invoice", r.message.name);
                            } else {
                                frappe.msgprint(r.message.message);
                            }
                        }
                    });
                }
            });

    dialog.show();
}

frappe.ui.form.on("Vehicle Invoice Detail", {
    vehicle: function(frm, cdt, cdn) {
        let row = frappe.get_doc(cdt, cdn);
        if (row.vehicle) {
            frappe.db.get_value("Vehicle", row.vehicle, ["custom_customer", "custom_branch", "custom_last_billed_upto_date"]).then(r => {
                if (r && r.message) {
                    frappe.model.set_value(cdt, cdn, "customer", r.message.custom_customer || "");
                    frappe.model.set_value(cdt, cdn, "branch", r.message.custom_branch || "");
                    frappe.model.set_value(cdt, cdn, "last_billed_upto_date", r.message.custom_last_billed_upto_date || "");
                }
            });
        } else {
            frappe.model.set_value(cdt, cdn, "customer", "");
            frappe.model.set_value(cdt, cdn, "branch", "");
            frappe.model.set_value(cdt, cdn, "last_billed_upto_date", "");
        }
    }
});

function load_vehicle_activities(frm) {
    if (!frm.fields_dict['custom_vehicle_activity_html']) return;
    
    let wrapper = frm.get_field('custom_vehicle_activity_html').$wrapper;
    wrapper.html('<p class="text-muted">Loading activities...</p>');

    let limit_start = frm.activity_page * frm.page_length;

    frappe.call({
        method: 'frappe.client.get_list',
        args: {
            doctype: 'Vehicle Activity Details',
            filters: { 'customer': frm.doc.name },
            fields: ['name', 'vehicle', 'last_activity_date', 'item'],
            limit_start: limit_start,
            limit_page_length: frm.page_length,
            order_by: 'creation desc'
        },
        callback: function(r) {
            let data = r.message || [];
            
            let html = `
                <table class="table table-bordered table-hover">
                    <thead style="background-color: #ec7d7d;">
                        <tr>
                            <th>ID</th>
                            <th>Vehicle</th>
                            <th>Last Activity Date</th>
                            <th>Item</th>
                        </tr>
                    </thead>
                    <tbody>
            `;

            if (data.length > 0) {
                data.forEach(row => {
                    html += `
                        <tr>
                            <td><a href="/app/vehicle-activity-details/${row.name}" target="_blank"><strong>${row.name}</strong></a></td>
                            <td>${row.vehicle || ''}</td>
                            <td>${row.last_activity_date || ''}</td>
                            <td>${row.item || ''}</td>
                        </tr>
                    `;
                });
            } else {
                html += `<tr><td colspan="4" class="text-center text-muted">No vehicle activities found on this page.</td></tr>`;
            }
            html += `</tbody></table>`;

            html += `
                <div style="display: flex; justify-content: space-between; align-items: center; margin-top: 10px;">
                    <button class="btn btn-default btn-sm btn-prev" ${frm.activity_page === 0 ? 'disabled' : ''}>
                        &larr; Previous
                    </button>
                    
                    <strong>Page ${frm.activity_page + 1}</strong>
                    
                    <button class="btn btn-default btn-sm btn-next" ${data.length < frm.page_length ? 'disabled' : ''}>
                        Next &rarr;
                    </button>
                </div>
            `;

            wrapper.html(html);

            // Pagination Button Clicks
            wrapper.find('.btn-prev').on('click', function() {
                frm.activity_page -= 1;
                load_vehicle_activities(frm);
            });

            wrapper.find('.btn-next').on('click', function() {
                frm.activity_page += 1;
                load_vehicle_activities(frm);
            });
        }
    });
}

frappe.ui.form.on("Customer Component Price", {
    async item_group(frm, cdt, cdn) {
        const row = locals[cdt][cdn];
        if (!row.item_group) return;
        const item_group = row.item_group;
        const { message } = await frappe.call({
            method: "fleet.custom_py.customer_custom.get_component_selling_price",
            type: "GET",
            args: {
                customer: frm.is_new() ? "" : frm.doc.name,
                company: frm.doc.custom_billing_company,
                item_group,
                date: row.effective_from || frappe.datetime.get_today()
            }
        });
        if (row.item_group !== item_group) return;
        row.__previous_price_currency = message.currency || "ZMW";
        await frappe.model.set_value(cdt, cdn, {
            default_price: message.rate || 0,
            default_price_currency: message.currency,
            item_type: item_group,
            use_selling_price: 1,
            customer_price: message.rate || 0,
            price_currency: message.currency || "ZMW"
        });
    },
    custom_customer_component_price_add(frm, cdt, cdn) {
        const row = locals[cdt][cdn];
        row.__previous_price_currency = row.price_currency || "ZMW";
    },
    async price_currency(frm, cdt, cdn) {
        const row = locals[cdt][cdn];
        if (row.__restoring_price_currency) return;
        const previous = row.__previous_price_currency || "ZMW";
        const target = row.price_currency;
        if (target === previous) return;
        if (!target) {
            row.__restoring_price_currency = true;
            await frappe.model.set_value(cdt, cdn, "price_currency", previous);
            row.__restoring_price_currency = false;
            return;
        }
        try {
            const response = await frappe.call({
                method: "fleet.custom_py.customer_custom.convert_component_price",
                freeze: true,
                args: {
                    customer: frm.is_new() ? "" : frm.doc.name,
                    company: frm.doc.custom_billing_company,
                    source: previous,
                    target,
                    amount: row.customer_price || 0
                }
            });
            await frappe.model.set_value(cdt, cdn, "customer_price", flt(response.message, precision("customer_price", row)));
            row.__previous_price_currency = target;
        } catch (error) {
            row.__restoring_price_currency = true;
            await frappe.model.set_value(cdt, cdn, "price_currency", previous);
            row.__restoring_price_currency = false;
        }
    }
});
