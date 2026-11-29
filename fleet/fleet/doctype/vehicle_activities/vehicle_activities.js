// Copyright (c) 2026, XBarq Technologies and contributors
// For license information, please see license.txt

frappe.ui.form.on("Vehicle Activities", {
	refresh(frm) {
		frm.trigger("show_imported_activities");
		if (frm.doc.customer) {
			frm.add_custom_button(__("Download GPS Activity Sheet"), () => {
				const customer = encodeURIComponent(frm.doc.customer);
				window.open(frappe.urllib.get_full_url(
					`/api/method/fleet.fleet.doctype.vehicle_activities.vehicle_activities.download_gps_activity_sheet?customer=${customer}`
				));
			});
		}
		// Add Download Errors button to the grid footer if not already added
		let grid = frm.fields_dict.vehicle_activity_error_details ? frm.fields_dict.vehicle_activity_error_details.grid : null;
		if (grid) {
			if (!grid.wrapper.find('.grid-footer .btn-custom-download-errors').length) {
				let btn = grid.add_custom_button(__("Download Errors"), () => {
					frm.trigger("download_errors");
				});
				if (btn) {
					btn.addClass('btn-custom-download-errors btn-primary');
					btn.css({
						"margin-left": "10px"
					});
				}
			}
		}
	},
	customer(frm) {
		frm.refresh();
	},
	show_imported_activities(frm) {
		if (frm.is_new()) return;
		frappe.call({
			method: "frappe.client.get_list",
			args: {
				doctype: "Vehicle Activity Details",
				filters: { vehicle_activity: frm.doc.name },
				fields: ["name", "vehicle", "item", "last_activity_date"],
				order_by: "vehicle asc, item asc",
				limit_page_length: 0
			},
			callback(r) {
				const rows = r.message || [];
				const escape = frappe.utils.escape_html;
				const body = rows.map(row => `<tr>
					<td><a href="/app/vehicle-activity-details/${encodeURIComponent(row.name)}">${escape(row.vehicle || "")}</a></td>
					<td>${escape(row.item || "")}</td>
					<td>${escape(frappe.datetime.str_to_user(row.last_activity_date))}</td>
				</tr>`).join("");
				frm.get_field("imported_activities").$wrapper.html(rows.length
					? `<div class="table-responsive"><table class="table table-bordered">
						<thead><tr><th>${__("Vehicle")}</th><th>${__("GPS Item")}</th><th>${__("Last Activity Date")}</th></tr></thead>
						<tbody>${body}</tbody></table></div>`
					: `<p class="text-muted">${__("No GPS activities imported yet.")}</p>`);
			}
		});
	},
	upload_file(frm) {
		if (frm.doc.upload_file && frm.is_dirty()) {
			frm.save();
		}
	},
	download_errors(frm) {
		let errors = frm.doc.vehicle_activity_error_details || [];
		if (errors.length === 0) {
			frappe.msgprint(__("No errors to download."));
			return;
		}

		window.open(frappe.urllib.get_full_url('/api/method/fleet.fleet.doctype.vehicle_activities.vehicle_activities.download_errors?name=' + encodeURIComponent(frm.doc.name)));
	}
});
