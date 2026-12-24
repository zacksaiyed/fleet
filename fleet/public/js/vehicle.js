frappe.ui.form.on('Vehicle', {
	refresh(frm) {
		render_vehicle_jobs_sidebar(frm);
		if (!frm.doc.__islocal) {
			frm.add_custom_button(__('Move to Another Customer'), function() {
				frappe.prompt([
					{
						label: __('New Customer'),
						fieldname: 'new_customer',
						fieldtype: 'Link',
						options: 'Customer',
						reqd: 1,
						get_query: function() {
							return {
								filters: [
									['name', '!=', frm.doc.custom_customer || '']
								]
							};
						}
					}
				], function(values) {
					frappe.call({
						method: 'fleet.erpnext_events.vehicle.move_to_another_customer',
						args: {
							vehicle_name: frm.doc.name,
							new_customer: values.new_customer
						},
						freeze: true,
						freeze_message: __('Moving Vehicle...'),
						callback: function(r) {
							frm.reload_doc();
							frappe.msgprint(__('Vehicle successfully moved to another customer.'));
						}
					});
				}, __('Move to Another Customer'), __('Move'));
			});
		}
	}
});

frappe.ui.form.on('Vehicle Item', {
	status(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (row.status === 'Removed') {
			if (!row.date_of_removal) {
				frappe.model.set_value(cdt, cdn, 'date_of_removal', row.date || frappe.datetime.get_today());
			}
		} else if (row.status === 'Installed') {
			if (!row.date_of_installation && !row.date) {
				const added_on = row.__islocal ? frappe.datetime.get_today()
					: (row.creation || frm.doc.creation || frappe.datetime.get_today()).slice(0, 10);
				frappe.model.set_value(cdt, cdn, 'date', added_on);
				frappe.model.set_value(cdt, cdn, 'date_of_installation', added_on);
			} else if (row.date && !row.date_of_installation) {
				frappe.model.set_value(cdt, cdn, 'date_of_installation', row.date);
			} else if (row.date_of_installation && !row.date) {
				frappe.model.set_value(cdt, cdn, 'date', row.date_of_installation);
			}
		}
	},
	date(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (row.date) {
			if (row.status === 'Installed') {
				frappe.model.set_value(cdt, cdn, 'date_of_installation', row.date);
			} else if (row.status === 'Removed') {
				frappe.model.set_value(cdt, cdn, 'date_of_removal', row.date);
			}
		}
	},
	date_of_installation(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (row.date_of_installation && row.status === 'Installed') {
			frappe.model.set_value(cdt, cdn, 'date', row.date_of_installation);
		}
	}
});


async function render_vehicle_jobs_sidebar(frm) {
	const sidebar = frm.sidebar?.sidebar;
	if (!sidebar) return;
	sidebar.find(".fleet-vehicle-jobs").remove();
	if (frm.is_new() || !frappe.model.can_read("Job")) return;
	const section = $('<div class="sidebar-menu fleet-vehicle-jobs"></div>').appendTo(sidebar);
	const heading = $('<div class="text-muted small mb-2"></div>').text(__("Jobs")).appendTo(section);
	const list = $('<div class="fleet-vehicle-jobs-list"></div>')
		.css({ maxHeight: "240px", overflowY: "auto", border: "1px solid var(--border-color)", borderRadius: "6px", padding: "8px" })
		.attr({ tabindex: "0", "aria-label": __("Vehicle Jobs") })
		.appendTo(section);
	const controls = $('<div class="flex justify-between mt-2"></div>').appendTo(section).hide();
	const up = $('<button type="button" class="btn btn-xs btn-default"></button>')
		.text(__("Top")).attr("aria-label", __("Scroll jobs to top"))
		.on("click", () => list[0].scrollTo({ top: 0, behavior: "smooth" })).appendTo(controls);
	const down = $('<button type="button" class="btn btn-xs btn-default"></button>')
		.text(__("Bottom")).attr("aria-label", __("Scroll jobs to bottom"))
		.on("click", () => list[0].scrollTo({ top: list[0].scrollHeight, behavior: "smooth" })).appendTo(controls);
	const update_scroll_controls = () => {
		const panel = list[0];
		controls.toggle(panel.scrollHeight > panel.clientHeight + 1);
		up.prop("disabled", panel.scrollTop <= 0);
		down.prop("disabled", panel.scrollTop + panel.clientHeight >= panel.scrollHeight - 1);
	};
	list.on("scroll", update_scroll_controls);
	list.text(__("Loading..."));
	const vehicle = frm.doc.name;
	try {
		const response = await frappe.call({
			method: "fleet.erpnext_events.vehicle_jobs.get_vehicle_jobs",
			type: "GET",
			args: { vehicle }
		});
		if (frm.doc.name !== vehicle || !section[0].isConnected) return;
		const jobs = response.message || [];
		heading.text(__("Jobs") + " (" + jobs.length + ")");
		list.empty();
		if (!jobs.length) list.append($('<div class="text-muted small"></div>').text(__("No linked jobs")));
		for (const job of jobs) {
			const row = $('<div class="mb-2"></div>').appendTo(list);
			$('<a></a>')
				.attr("href", "/app/job/" + encodeURIComponent(job.name))
				.text(job.name)
				.on("click", event => {
					if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
					event.preventDefault();
					frappe.set_route("Form", "Job", job.name);
				})
				.appendTo(row);
			const date = job.date ? frappe.datetime.str_to_user(job.date) : "";
			$('<div class="text-muted small"></div>').text([date, job.task_type, __(job.status)].filter(Boolean).join(" · ")).appendTo(row);
		}
		requestAnimationFrame(update_scroll_controls);
	} catch (error) {
		if (frm.doc.name === vehicle) list.text(__("Unable to load jobs"));
	}
}
