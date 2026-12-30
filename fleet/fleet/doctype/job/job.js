frappe.dom.set_style(`
	.hide-replace-against [data-fieldname="replace_against"] {
		display: none !important;
	}
	.hide-removal-reason [data-fieldname="removal_reason"] {
		display: none !important;
	}
`);

function is_unit_accessory(row) {
	return ["Panic Button", "Immobilizer"].includes(row.item_type);
}

function job_accessory_actions(type) {
	const actions = [];
	if (["Installation", "Accessory", "Checkup", "Re-Installation", "Swap"].includes(type)) {
		actions.push({value: "install", label: __("Install from technician stock"), source: "technician"});
	}
	if (["Checkup", "Removal", "Swap"].includes(type)) {
		actions.push({value: "remove", label: __("Return to technician"), source: "vehicle"});
	}
	if (type === "Swap") {
		actions.push({value: "reuse", label: __("Move to new vehicle"), source: "vehicle"});
	}
	return actions;
}

function add_job_accessories(frm, action, item, serials) {
	const used = new Set([...(frm.doc.item_installed_removed || []), ...(frm.doc.items || [])]
		.map(row => row.serial_no).filter(Boolean));
	const allowed = new Set(item?.serial_nos || []);
	if (!item || !is_unit_accessory(item) || !serials?.length ||
		new Set(serials).size !== serials.length || serials.some(n => !allowed.has(n) || used.has(n))) {
		frappe.msgprint(__("Select distinct available serial numbers that are not already on the job."));
		return false;
	}
	const swap = frm.doc.task_type === "Swap";
	for (const serial_no of serials) {
		const fields = {
			serial_no, item_type: item.item_type, item_name: item.item_name, brand: item.brand,
		};
		if (action !== "install") {
			const removal = {...fields, item: item.item, installed_or_removed: "Removed", is_chargeable: 0};
			if (frm.doc.task_type === "Removal") {
				removal.destination = "Technician";
				frm.add_child("removal_items", {
					...fields, item: item.item, destination: "Technician", warehouse: frm.doc.technician_warehouse,
				});
			}
			frm.add_child("item_installed_removed", removal);
		}
		if (swap && action !== "remove") {
			frm.add_child("items", {
				...fields, items: item.item, source: action === "reuse" ? "Old Vehicle" : "Technician",
			});
		} else if (action === "install") {
			frm.add_child("item_installed_removed", {
				...fields, item: item.item, installed_or_removed: "Installed",
				is_chargeable: ["Installation", "Accessory"].includes(frm.doc.task_type) ? 1 : (frm.doc.is_chargeable || 0),
			});
		}
	}
	frm.refresh_field("item_installed_removed");
	if (swap) frm.refresh_field("items");
	if (frm.doc.task_type === "Removal") frm.refresh_field("removal_items");
	return true;
}

async function show_job_accessories(frm) {
	const doc = frm.doc;
	const context = () => [doc.name, doc.task_type, doc.status, doc.vehicle_number,
		doc.customer, doc.assigned_technician, doc.technician_warehouse, doc.customer_warehouse].join("|");
	const initial = context();
	const actions = job_accessory_actions(doc.task_type);
	const {message} = await frappe.call({
		method: "fleet.custom_py.accessory_units.get_job_accessories",
		type: "GET", args: {job: doc.name}, freeze: true,
	});
	if (!message || frm.doc !== doc || initial !== context()) return;
	const used = new Set([...(doc.item_installed_removed || []), ...(doc.items || [])].map(r => r.serial_no));
	const choices = actions.flatMap(action => (message[action.source] || []).map(item => ({
		action, item: {...item, serial_nos: item.serial_nos.filter(n => !used.has(n))},
	}))).filter(choice => choice.item.serial_nos.length);
	if (!choices.length) return frappe.msgprint(__("No available accessory serials for this job."));
	const dialog = new frappe.ui.Dialog({
		title: __("Select Accessories"), no_submit_on_enter: true,
		fields: [
			{
				fieldname: "choice", label: __("Action and Item"), fieldtype: "Select", reqd: 1,
				options: choices.map(({action, item}, i) => ({
					value: String(i + 1),
					label: frappe.utils.escape_html([action.label, item.item_type, item.item].join(" · ")),
				})),
				onchange: () => dialog.set_value("serials", []),
			},
			{
				fieldname: "serials", label: __("Serial Numbers"), fieldtype: "MultiSelectList", reqd: 1,
				get_data(txt) {
					const item = choices[Number(dialog.get_value("choice")) - 1]?.item;
					const filter = (txt || "").trim().toLowerCase();
					return (item?.serial_nos || []).filter(n => n.toLowerCase().includes(filter));
				},
			},
		],
		primary_action_label: __("Add Selected"),
		primary_action({choice, serials}) {
			if (frm.doc !== doc || initial !== context()) {
				return frappe.msgprint(__("Job details changed. Open Select Accessories again."));
			}
			const selected = choices[Number(choice) - 1];
			if (selected && add_job_accessories(frm, selected.action.value, selected.item, serials)) dialog.hide();
		},
	});
	dialog.show();
}

frappe.ui.form.on("Job Item", {
	item(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (!row.item || !is_unit_accessory(row)) row.serial_no = null;
		if (!row.item) return;

		if (
			frm.doc.task_type !== "Re-Installation"
			&& ["In Progress", "In Review"].includes(frm.doc.status)
			&& row.item && !is_unit_accessory(row)
			&& row.installed_or_removed === "Installed"
		) {
			set_item_lock(row.item, true);
		}

		const duplicate = (frm.doc.item_installed_removed || []).find(
			r => r.item === row.item && r.name !== cdn
		);
		if (duplicate && !is_unit_accessory(row)) {
			frappe.show_alert({ message: __("{0} is already added.", [row.item_name || row.item]), indicator: "red" }, 5);
			frappe.model.remove_from_locals(cdt, cdn);
			frm.refresh_field("item_installed_removed");
			return;
		}

		// Cross-job check for normal installations.
		// Re-Installation intentionally reuses an item already installed on this vehicle.
		if (
			!is_unit_accessory(row) && row.installed_or_removed !== "Removed"
			&& frm.doc.task_type !== "Re-Installation"
		) {
			frappe.call({
				method: "fleet.fleet.doctype.job.job.check_item_available",
				args: { item: row.item, current_job: frm.doc.name },
				callback(r) {
					if (r.message) {
						frappe.show_alert({
							message: __("{0} is already installed in {1}.", [row.item_name || row.item, r.message]),
							indicator: "red",
						}, 6);
						frappe.model.remove_from_locals(cdt, cdn);
						frm.refresh_field("item_installed_removed");
					}
				},
			});
		}
		if (frm.doc.task_type === "Removal" || row.installed_or_removed === "Removed") {
			frappe.model.set_value(cdt, cdn, "is_chargeable", 0);
			frappe.model.set_value(cdt, cdn, "chargeable_reason", "");
			frappe.model.set_value(cdt, cdn, "chargeable_reason_description", "");
			frappe.model.set_value(cdt, cdn, "replace_against", null);
		} else if (row.installed_or_removed === "Installed") {
			frappe.model.set_value(cdt, cdn, "is_chargeable", 1);
		}

		if (frm.doc.task_type !== "Checkup" || row.installed_or_removed !== "Installed") {
			frappe.model.set_value(cdt, cdn, "replace_against", null);
		}
		if (frm.doc.task_type !== "Removal") {
			frappe.model.set_value(cdt, cdn, "removal_reason", null);
		}
	},
	item_installed_removed_add(frm, cdt, cdn) {
		if (frm.doc.task_type === "Removal") {
			frappe.model.set_value(cdt, cdn, "installed_or_removed", "Removed");
			frappe.model.set_value(cdt, cdn, "is_chargeable", 0);
		} else {
			frappe.model.set_value(cdt, cdn, "installed_or_removed", "Installed");
			frappe.model.set_value(cdt, cdn, "is_chargeable", 1);
		}
		if (frm.doc.task_type !== "Checkup") {
			frappe.model.set_value(cdt, cdn, "replace_against", null);
		}
		if (frm.doc.task_type !== "Removal") {
			frappe.model.set_value(cdt, cdn, "removal_reason", null);
		}
	},
	item_installed_removed_remove(frm, cdt, cdn) {
		const row = locals[cdt][cdn];

		if (
			frm.doc.task_type !== "Re-Installation"
			&& ["In Progress", "In Review"].includes(frm.doc.status)
			&& row.item && !is_unit_accessory(row)
			&& row.installed_or_removed === "Installed"
		) {
			frappe.db.set_value(
				"Item",
				row.item,
				"custom_is_locked",
				0
			);
		}
	},

	installed_or_removed(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		const val = row.installed_or_removed;
		const task_type = frm.doc.task_type;

		const install_only_types = ["Installation", "Accessory", "Re-Installation"];
		const remove_only_types = ["Removal"];

		if (install_only_types.includes(task_type)) {
			// Only "Installed" allowed
			if (val === "Removed") {
				frm.fields_dict["item_installed_removed"].grid.grid_rows_by_docname[cdn].remove();
				frappe.show_alert({ message: __("Only 'Installed' is allowed for this task type."), indicator: "red" }, 4);
				return;
			}
		} else if (remove_only_types.includes(task_type)) {
			// Only "Removed" allowed
			if (val === "Installed") {
				frm.fields_dict["item_installed_removed"].grid.grid_rows_by_docname[cdn].remove();
				frappe.show_alert({ message: __("Only 'Removed' is allowed for this task type."), indicator: "red" }, 4);
				return;
			}
		}
		if (val === "Installed") {
			if (task_type !== "Removal") {
				frappe.model.set_value(cdt, cdn, "is_chargeable", 1);
			} else {
				frappe.model.set_value(cdt, cdn, "is_chargeable", 0);
			}
		} else if (val === "Removed") {
			frappe.model.set_value(cdt, cdn, "is_chargeable", 0);
			frappe.model.set_value(cdt, cdn, "chargeable_reason", "");
			frappe.model.set_value(cdt, cdn, "chargeable_reason_description", "");
		}

		if (val !== "Installed" || frm.doc.task_type !== "Checkup") {
			frappe.model.set_value(cdt, cdn, "replace_against", null);
		}
		if (frm.doc.task_type !== "Removal") {
			frappe.model.set_value(cdt, cdn, "removal_reason", null);
		}

		frappe.model.set_value(cdt, cdn, "item", null);
	},

	replace_against(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (!row) return;

		if (frm.doc.task_type !== "Checkup" || row.installed_or_removed !== "Installed") {
			if (row.replace_against) {
				frappe.model.set_value(cdt, cdn, "replace_against", null);
			}
			return;
		}

		if (row.replace_against && row.installed_or_removed === "Installed") {
			const old_item = row.replace_against;
			const already_removed = (frm.doc.item_installed_removed || []).some(
				r => r.item === old_item && r.installed_or_removed === "Removed"
			);
			if (!already_removed) {
				frappe.db.get_value("Item", old_item, ["name", "item_name", "custom_item_type", "brand"], (item_data) => {
					if (item_data && locals[cdt][cdn]?.replace_against === old_item) {
						const rem = frm.add_child("item_installed_removed");
						rem.item = old_item;
						rem.item_name = item_data.item_name || "";
						rem.item_type = item_data.custom_item_type || "";
						rem.brand = item_data.brand || "";
						rem.installed_or_removed = "Removed";
						rem.is_chargeable = 0;
						rem.replace_against = null;
						rem.chargeable_reason = "";
						rem.chargeable_reason_description = "";
						frm.refresh_field("item_installed_removed");
					}
				});
			}
		}
	},
});

frappe.ui.form.on("Removal Items", {
	destination(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (!row) return;
		if (frm.doc.task_type === "Removal") {
			frappe.model.set_value(cdt, cdn, "warehouse", frm.doc.technician_warehouse || "");
		} else {
			if (row.destination === "Customer") {
				frappe.model.set_value(cdt, cdn, "warehouse", frm.doc.customer_warehouse || "");
			} else {
				frappe.model.set_value(cdt, cdn, "warehouse", frm.doc.technician_warehouse || "");
			}
		}
		if (row.destination !== "Customer") {
			frappe.model.set_value(cdt, cdn, "removal_reason", "");
		}
		if (frm.doc.item_installed_removed) {
			const item_row = frm.doc.item_installed_removed.find(r => r.item === row.item && (r.serial_no || "") === (row.serial_no || ""));
			if (item_row) {
				frappe.model.set_value(item_row.doctype, item_row.name, "destination", row.destination);
				if (row.destination !== "Customer") {
					frappe.model.set_value(item_row.doctype, item_row.name, "removal_reason", "");
				}
			}
		}
	},
	removal_reason(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (!row) return;
		if (frm.doc.item_installed_removed) {
			const item_row = frm.doc.item_installed_removed.find(r => r.item === row.item && (r.serial_no || "") === (row.serial_no || ""));
			if (item_row) {
				frappe.model.set_value(item_row.doctype, item_row.name, "removal_reason", row.removal_reason || "");
			}
		}
	}
});

frappe.ui.form.on("Job Item", {
	destination(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (!row) return;
		if (row.destination !== "Customer") {
			frappe.model.set_value(cdt, cdn, "removal_reason", "");
		}
		if (frm.doc.removal_items) {
			const rem_row = frm.doc.removal_items.find(r => r.item === row.item && (r.serial_no || "") === (row.serial_no || ""));
			if (rem_row) {
				frappe.model.set_value(rem_row.doctype, rem_row.name, "destination", row.destination);
				const wh = frm.doc.task_type === "Removal"
					? frm.doc.technician_warehouse
					: (row.destination === "Customer" ? frm.doc.customer_warehouse : frm.doc.technician_warehouse);
				frappe.model.set_value(rem_row.doctype, rem_row.name, "warehouse", wh || "");
				if (row.destination !== "Customer") {
					frappe.model.set_value(rem_row.doctype, rem_row.name, "removal_reason", "");
				}
			}
		}
	},
	removal_reason(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (!row) return;
		if (frm.doc.removal_items) {
			const rem_row = frm.doc.removal_items.find(r => r.item === row.item && (r.serial_no || "") === (row.serial_no || ""));
			if (rem_row) {
				frappe.model.set_value(rem_row.doctype, rem_row.name, "removal_reason", row.removal_reason || "");
			}
		}
	}
});

frappe.ui.form.on("Job Image", {
	image(frm, cdt, cdn) {
		render_job_images(frm);
		if (!frm.is_new()) {
			frappe.db.get_value("Job", frm.doc.name, "modified", (r) => {
				if (r && r.modified) {
					frm.doc.modified = r.modified;
				}
			});
		}
	},
});

function _attachVehicleNumberMask(frm) {
	const field = frm.get_field("vehicle_number");
	// if (e.key === " ") { e.preventDefault(); return; }

	if (!field || !field.$input) return;

	field.$input.off("keydown.vnr input.vnr blur.vnr");

	// // Block spaces, non-alphanumeric, and position-based mismatches while typing
	// field.$input.on("keydown.vnr", function (e) {
	// 	const isNav  = [8, 9, 13, 27, 35, 36, 37, 38, 39, 40, 46].includes(e.keyCode);
	// 	const isCtrl = (e.ctrlKey || e.metaKey) && [65, 67, 86, 88, 90].includes(e.keyCode);
	// 	if (isNav || isCtrl) return;
	// 	if (e.key === " ") { e.preventDefault(); return; }
	// 	if (!/^[a-zA-Z0-9]$/.test(e.key)) { e.preventDefault(); return; }

	// 	const hasSel = this.selectionStart !== this.selectionEnd;
	// 	const pos    = this.selectionStart;
	// 	if (!hasSel) {
	// 		if (this.value.replace(/[^a-zA-Z0-9]/g, "").length >= 7) { e.preventDefault(); return; }
	// 		if (pos < 3  && !/^[a-zA-Z]$/.test(e.key)) { e.preventDefault(); return; }
	// 		if (pos >= 3 && !/^\d$/.test(e.key))        { e.preventDefault(); return; }
	// 	}
	// });

	// // Normalize on every input (handles paste, autofill, etc.)
	// field.$input.on("input.vnr", function () {
	// 	const cursor = this.selectionStart;
	// 	let letters = "", digits = "";
	// 	for (const ch of this.value.toUpperCase().replace(/[^A-Z0-9]/g, "")) {
	// 		if (/[A-Z]/.test(ch) && letters.length < 3)                         letters += ch;
	// 		else if (/[0-9]/.test(ch) && letters.length === 3 && digits.length < 4) digits += ch;
	// 	}
	// 	const fmt = letters + digits;
	// 	if (this.value !== fmt) {
	// 		this.value = fmt;
	// 		this.setSelectionRange(Math.min(cursor, fmt.length), Math.min(cursor, fmt.length));
	// 	}
	// 	frm.doc.vehicle_number = this.value;
	// 	frm.dirty();
	// });

	// Validate and fetch details once the user leaves the field.
	// The Frappe form event is unreliable here because the mask sets frm.doc directly,
	// so Frappe sometimes sees "no change" on blur and skips the trigger.
	field.$input.on("blur.vnr", function () {
		const val = this.value;
		if (!val || val.length === 7) {
			fetch_vehicle_details(frm);
		}
	});
}

frappe.ui.form.on("Job", {
	before_save(frm) {
		if (!frm.is_new()) {
			return frappe.db.get_value("Job", frm.doc.name, "modified").then((r) => {
				if (r && r.message && r.message.modified) {
					frm.doc.modified = r.message.modified;
				}
			});
		}
	},

	onload_post_render(frm) {
		_toggle_replace_against(frm);
		_toggle_removal_reason(frm);
	},

	refresh(frm) {
		_attachVehicleNumberMask(frm);
		render_vehicle_items(frm);
        
		function render_copy_buttons_in_grid(frm) {
			
			let $installed_wrapper = frm.fields_dict.item_installed_removed.$wrapper;
			if ($installed_wrapper) {
				$installed_wrapper.find('.grid-row [data-fieldname="item"], .grid-row [data-fieldname="item_name"], .grid-row [data-fieldname="custom_device_id"]').each(function() {
					
					if ($(this).closest('.grid-heading-row').length > 0 || $(this).closest('.grid-row-check').length > 0) return;

					let $staticArea = $(this).find('.static-area');
					if ($staticArea.length === 0) return;

					let val = $staticArea.text().trim();
					
					if (!val) {
						$(this).find('.custom-copy-icon').remove();
						$(this).css('padding-right', '');
						return;
					}

					if (val && $(this).find('.custom-copy-icon').length === 0) {
						$(this).css({'position': 'relative', 'padding-right': '25px'});
						
						let iconBtn = document.createElement('a');
						iconBtn.className = 'custom-copy-icon text-muted';
						iconBtn.style.cssText = 'position: absolute; right: 5px; top: 50%; transform: translateY(-50%); cursor: pointer; z-index: 100; color: #8D99A6; display: flex; align-items: center; justify-content: center;';
						iconBtn.title = "Copy";
						iconBtn.innerHTML = '<svg style="width: 14px; height: 14px;" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>';
						
						iconBtn.addEventListener('click', function(e) {
							e.stopPropagation(); 
							e.preventDefault();
							frappe.utils.copy_to_clipboard(val);
							frappe.show_alert({message: val + ' Copied!', indicator: 'green'});
							
							iconBtn.style.color = '#28a745';
							setTimeout(() => { iconBtn.style.color = '#8D99A6'; }, 1000);
						}, true);
						
						$(this).append(iconBtn);
					}
				});
			}

			let $vehicle_details_wrapper = frm.fields_dict.item_details.$wrapper;
			if ($vehicle_details_wrapper) {
				$vehicle_details_wrapper.find('.custom-vehicle-item-table td:nth-child(2), .custom-vehicle-item-table td:nth-child(3)').each(function() {
					let val = $(this).text().trim();
					if (!val) return;

					if (!$(this).is('th') && $(this).find('.custom-copy-icon').length === 0) {
						if (val && val !== 'Item Type' && val !== 'Item') {
							$(this).css({'position': 'relative', 'padding-right': '25px'});
							
							let iconBtn = document.createElement('a');
							iconBtn.className = 'custom-copy-icon text-muted';
							iconBtn.style.cssText = 'position: absolute; right: 5px; top: 50%; transform: translateY(-50%); cursor: pointer; z-index: 100; color: #8D99A6; display: flex; align-items: center; justify-content: center;';
							iconBtn.title = "Copy";
							iconBtn.innerHTML = '<svg style="width: 14px; height: 14px;" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>';
							
							iconBtn.addEventListener('click', function(e) {
								e.stopPropagation(); 
								e.preventDefault();
								frappe.utils.copy_to_clipboard(val);
								frappe.show_alert({message: val + ' Copied!', indicator: 'green'});
								
								iconBtn.style.color = '#28a745';
								setTimeout(() => { iconBtn.style.color = '#8D99A6'; }, 1000);
							}, true);
							
							$(this).append(iconBtn);
						}
					}
				});
			}
		}

		setTimeout(() => render_copy_buttons_in_grid(frm), 500);

		if (frm.fields_dict.item_installed_removed && frm.fields_dict.item_installed_removed.grid) {
			let grid = frm.fields_dict.item_installed_removed.grid;
			if (!grid._copy_event_bound) {
				grid._copy_event_bound = true;
				grid.wrapper.on('DOMSubtreeModified', function() {
					if (window._copy_timer) clearTimeout(window._copy_timer);
					window._copy_timer = setTimeout(() => {
						render_copy_buttons_in_grid(frm);
					}, 200);
				});
			}
		}

		const roles = frappe.user_roles;
		const is_erp_crm = roles.includes("System Manager") || roles.includes("Administrator") || roles.includes("Fleet Administrator") || roles.includes("Fleet Manager") || roles.includes("Support Team");
		const is_tech_only = roles.includes("Technician") && !is_erp_crm;

		if (frm.doc.task_type !== "Checkup") {
			(frm.doc.item_installed_removed || []).forEach(row => {
				row.replace_against = null;
			});
		}

		if (frm.doc.task_type !== "Removal") {
			(frm.doc.item_installed_removed || []).forEach(row => {
				row.removal_reason = null;
			});
		}

		if (frm.is_new()) {
			if (!["Checkup", "Re-Installation", "Removal"].includes(frm.doc.task_type)) {
				frm.set_value("is_chargeable", 1);
			} else if (frm.doc.task_type === "Removal") {
				frm.set_value("is_chargeable", 0);
			}
		}

		const is_reinstall = frm.doc.task_type === "Re-Installation";
		frm.toggle_display("is_chargeable", is_reinstall);
		frm.toggle_display("chargeable_reason", is_reinstall && !!frm.doc.is_chargeable);
		frm.toggle_display("chargeable_reason_description", is_reinstall && !!frm.doc.is_chargeable);
		_toggle_replace_against(frm);
		_toggle_removal_reason(frm);

		if (["Installation", "Accessory"].includes(frm.doc.task_type)) {
			frm.set_value("is_chargeable", 1);
			frm.set_df_property("is_chargeable", "read_only", 1);
		} else if (is_reinstall) {
			frm.set_df_property("is_chargeable", "read_only", 0);
		} else if (is_erp_crm) {
			frm.set_df_property("is_chargeable", "read_only", 0);
		} else if (is_tech_only) {
			frm.set_df_property("is_chargeable", "read_only", 1);
		}

		if (frm.is_new()) {
			return;
		}
		render_job_images(frm)

		set_get_queries(frm)

		frm.add_custom_button(__("Go to Chat"), () => {
			go_to_chat(frm);
		});

		for (const table of ["items", "item_installed_removed", "removal_items"]) {
			frm.set_query("serial_no", table, (doc, cdt, cdn) => {
				const row = locals[cdt][cdn];
				const from_customer = table === "removal_items" || row.installed_or_removed === "Removed" || row.source === "Old Vehicle";
				const warehouse = from_customer ? doc.customer_warehouse : doc.technician_warehouse;
				return {filters: {item_code: row.item || row.items || "", warehouse: warehouse || "", status: "Active"}};
			});
		}
		frm.set_query("item", "item_installed_removed", function (doc, cdt, cdn) {
			const row = locals[cdt][cdn];
			const task_type = (doc.task_type || "").trim();

			// Re-Installation:
			// show all items already installed on this exact vehicle.
			// No warehouse filter and no custom_is_locked filter.
			// if (task_type === "Re-Installation") {
			// 	if (!doc.vehicle_number) return {};

			// 	return {
			// 		query: "fleet.fleet.doctype.job.job.get_reinstallation_items",
			// 		filters: {
			// 			vehicle_number: doc.vehicle_number || "",
			// 			customer: doc.customer || "",
			// 		},
			// 	};
			// }

			// Normal Installed flow:
			// Installation / Accessory / Checkup-installed
			if (row.installed_or_removed === "Installed") {
				if (!doc.technician_warehouse) return {};

				return {
					query: "fleet.fleet.doctype.job.job.get_items_in_warehouse",
					filters: {
						warehouse: doc.technician_warehouse,
						custom_is_locked: 0,
					},
				};
			}

			// Removal flow
			if (row.installed_or_removed === "Removed") {
				if (!doc.customer_warehouse) return {};

				return {
					query: "fleet.fleet.doctype.job.job.get_removable_items",
					filters: {
						warehouse: doc.customer_warehouse,
						vehicle_number: doc.vehicle_number || "",
						customer: doc.customer || "",
					},
				};
			}

			return {};
		});

		frm.set_query("replace_against_serial_no", "item_installed_removed", (doc, cdt, cdn) => ({
			filters: {item_code: locals[cdt][cdn].replace_against || "", warehouse: doc.customer_warehouse || "", status: "Active"},
		}));
		frm.set_query("replace_against", "item_installed_removed", function (doc, cdt, cdn) {
			const row = locals[cdt][cdn];
			if (doc.task_type === "Checkup" && (!row || row.installed_or_removed === "Installed")) {
				if (!doc.customer_warehouse) return {};
				return {
					query: "fleet.fleet.doctype.job.job.get_removable_items",
					filters: {
						warehouse: doc.customer_warehouse,
						vehicle_number: doc.vehicle_number || "",
						customer: doc.customer || "",
					},
				};
			}
			return { filters: { name: ["in", [""]] } };
		});

		frm.set_query("chargeable_reason", "item_installed_removed", function (doc, cdt, cdn) {
			return {
				filters: {
					job_type: doc.task_type
				}
			};
		});

		frm.set_query("items", "items", function (doc, cdt, cdn) {
			const row = locals[cdt][cdn];
			if (row.source === "Technician") {
				if (!doc.technician_warehouse) return {};
				return {
					query: "fleet.fleet.doctype.job.job.get_items_in_warehouse",
					filters: { warehouse: doc.technician_warehouse, custom_is_locked: 0 },
				};
			} else if (row.source === "Old Vehicle") {
				if (!doc.customer_warehouse) return {};
				return {
					query: "fleet.fleet.doctype.job.job.get_removable_items",
					filters: {
						warehouse: doc.customer_warehouse,
						vehicle_number: doc.vehicle_number || "",
						customer: doc.customer || "",
					},
				};
			}
			return {};
		});

		if (frm.is_new()) return;

		const is_support = roles.includes("Support Team");
		const is_tech = roles.includes("Technician");
		const status = frm.doc.status;

		if (["Completed", "Cancelled"].includes(status)) {
			frm.disable_save();
			Object.keys(frm.fields_dict).forEach(fn => {
				const f = frm.fields_dict[fn];
				if (f?.df && !f.df.read_only) {
					frm.set_df_property(fn, "read_only", 1);
				}
			});
		}

		if (status === "In Review") {
			const can_edit = is_support
				|| roles.includes("Fleet Administrator")
				|| roles.includes("Fleet Manager");

			if (!can_edit) {
				// Technician: full lock, no save
				frm.disable_save();
				frm.fields.forEach(f => {
					frm.set_df_property(f.df.fieldname, "read_only", 1);
				});
			} else {
				// Support / Fleet Admin / Fleet Manager: lock everything except specific fields
				const editable = new Set([
					"vehicle_number", "make", "model", "color", "type",
					"item_installed_removed", "job_images",
					"new_vehicle_number", "swap_make", "swap_model", "swap_color", "swap_type", "items",
					"removal_items",
				]);
				frm.fields.forEach(f => {
					if (!editable.has(f.df.fieldname)) {
						frm.set_df_property(f.df.fieldname, "read_only", 1);
					}
				});
			}
			frm.refresh_fields();
		}

		const accessory_grid = frm.doc.task_type === "Swap" ? "items" : "item_installed_removed";
		if (["Pending", "In Progress", "On Hold", "In Review"].includes(status) &&
			job_accessory_actions(frm.doc.task_type).length &&
			frm.fields_dict[accessory_grid]?.grid?.is_editable() &&
			frappe.meta.has_field("Job Item", "serial_no")) {
			frm.add_custom_button(__("Select Accessories"), () => show_job_accessories(frm));
		}

		// SUPPORT TEAM + TECHNICIAN
		if (is_support || is_tech) {
			if (status === "In Progress") {
				frm.add_custom_button(__("Mark as Done"), () => {
					if (frm.doc.task_type === "Swap") {
						if (!frm.doc.new_vehicle_number) {
							frappe.msgprint(__("New Vehicle Number is mandatory before marking a Swap job as Done."));
							return;
						}
						if (!frm.doc.swap_type) {
							frappe.msgprint(__("New Vehicle Type is mandatory before marking a Swap job as Done."));
							return;
						}
						if (!frm.doc.swap_make) {
							frappe.msgprint(__("New Vehicle Make is mandatory before marking a Swap job as Done."));
							return;
						}
						if (!frm.doc.swap_model) {
							frappe.msgprint(__("New Vehicle Model is mandatory before marking a Swap job as Done."));
							return;
						}
					}
					_job_action_with_comment(frm, "done", __("Done Comment"), "done_comment");
				}).addClass("btn-primary").hide();
			}

			if (status === "On Hold") {
				frm.add_custom_button(__("Reopen"), () =>
					_job_action(frm, "reopen")
				).addClass("btn-primary");
			}
		}

		// SUPPORT TEAM ONLY
		if (is_support) {
			if (["Pending", "In Progress", "In Review"].includes(status)) {
				frm.add_custom_button(__("Complete"), () => {
					const proceed = () => {
						frappe.call({
							method: "fleet.fleet.doctype.job.job.validate_installation_requirements",
							args: { job: frm.doc.name },
							freeze: true,
							freeze_message: __("Validating requirements..."),
							callback(r) {
								if (r.exc) return;
								_job_action_with_comment(frm, "complete", __("Completion Comment"), "completion_comment");
							}
						});
					};

					if (frm.is_dirty()) {
						frm.save(null, proceed);
					} else {
						proceed();
					}
				}).removeClass("btn-default btn-secondary").addClass("btn-success").css("background-color", "#28a745").css("border-color", "#28a745").css("color", "#fff");
			}

			if (status === "In Review") {
				frm.add_custom_button(__("Mark as Pending"), () =>
					_job_action(frm, "mark_pending")
				).removeClass("btn-default").addClass("btn-warning");
			}

			if (["Pending", "In Progress"].includes(status)) {
				frm.add_custom_button(__("Hold"), () =>
					_job_hold_action(frm)
				);
			}

			if (!["Completed", "Cancelled"].includes(status)) {
				frm.add_custom_button(__("Cancel Job"), () => {
					frappe.confirm(__("Cancel this job? This cannot be undone."),
						() => _job_action(frm, "cancel")
					);
				});
			}
		}

	},

	assigned_technician(frm) {
		if (frm.doc.assigned_technician) {
			frappe.db.get_value("Warehouse",
				{ custom_employee: frm.doc.assigned_technician, disabled: 0 }, "name",
				(r) => { frm.set_value("technician_warehouse", r?.name || null); }
			);
		}
	},
	job_images_add(frm) {
		render_job_images(frm);
	},

	job_images_remove(frm) {
		render_job_images(frm);
	},
	vehicle_number(frm) {
		fetch_vehicle_details(frm);
		render_vehicle_items(frm);
	},

	task_type(frm) {
		set_get_queries(frm)
		// Re-run the vehicle check when task type changes while a number is already entered
		fetch_vehicle_details(frm);

		if (frm.doc.task_type === "Removal") {
			frm.set_value("is_chargeable", 0);
			frm.set_value("chargeable_reason", "");
			frm.set_value("chargeable_reason_description", "");
			(frm.doc.item_installed_removed || []).forEach((row) => {
				frappe.model.set_value(row.doctype, row.name, "installed_or_removed", "Removed");
				frappe.model.set_value(row.doctype, row.name, "is_chargeable", 0);
				frappe.model.set_value(row.doctype, row.name, "chargeable_reason", "");
				frappe.model.set_value(row.doctype, row.name, "chargeable_reason_description", "");
			});
			frm.refresh_field("item_installed_removed");
		} else if (["Installation", "Accessory", "Swap"].includes(frm.doc.task_type)) {
			frm.set_value("is_chargeable", 1);
			(frm.doc.item_installed_removed || []).forEach((row) => {
				if (row.installed_or_removed === "Installed") {
					frappe.model.set_value(row.doctype, row.name, "is_chargeable", 1);
				} else {
					frappe.model.set_value(row.doctype, row.name, "is_chargeable", 0);
				}
			});
			frm.refresh_field("item_installed_removed");
		} else if (frm.is_new() && !["Checkup", "Re-Installation"].includes(frm.doc.task_type)) {
			frm.set_value("is_chargeable", 1);
		}

		const roles = frappe.user_roles;
		const is_erp_crm = roles.includes("System Manager") || roles.includes("Administrator") || roles.includes("Fleet Administrator") || roles.includes("Fleet Manager") || roles.includes("Support Team");
		const is_tech_only = roles.includes("Technician") && !is_erp_crm;

		const is_reinstall = frm.doc.task_type === "Re-Installation";
		frm.toggle_display("is_chargeable", is_reinstall);
		frm.toggle_display("chargeable_reason", is_reinstall && !!frm.doc.is_chargeable);
		if (frm.doc.task_type !== "Checkup") {
			(frm.doc.item_installed_removed || []).forEach(row => {
				row.replace_against = null;
			});
			frm.refresh_field("item_installed_removed");
		}
		if (frm.doc.task_type !== "Removal") {
			(frm.doc.item_installed_removed || []).forEach(row => {
				row.removal_reason = null;
			});
			frm.refresh_field("item_installed_removed");
		}
		_toggle_replace_against(frm);
		_toggle_removal_reason(frm);

		if (["Installation", "Accessory"].includes(frm.doc.task_type)) {
			frm.set_value("is_chargeable", 1);
			frm.set_df_property("is_chargeable", "read_only", 1);
		} else if (is_reinstall) {
			frm.set_df_property("is_chargeable", "read_only", 0);
		} else if (is_erp_crm) {
			frm.set_df_property("is_chargeable", "read_only", 0);
		} else if (is_tech_only) {
			frm.set_df_property("is_chargeable", "read_only", 1);
		}
	},

	is_chargeable(frm) {
		const is_reinstall = frm.doc.task_type === "Re-Installation";
		frm.toggle_display("chargeable_reason", is_reinstall && !!frm.doc.is_chargeable);
		frm.toggle_display("chargeable_reason_description", is_reinstall && !!frm.doc.is_chargeable);

		if (["Installation", "Accessory", "Re-Installation"].includes(frm.doc.task_type)) {
			const val = frm.doc.is_chargeable ? 1 : 0;
			(frm.doc.item_installed_removed || []).forEach((row) => {
				if (row.installed_or_removed === "Installed") {
					frappe.model.set_value(row.doctype, row.name, "is_chargeable", val);
				}
			});
			frm.refresh_field("item_installed_removed");
		}
	},

	async validate(frm) {
		if (!frm.doc.vehicle_number || !frm.doc.customer || frm.doc.task_type === "Installation") return;
		// const vnum = frm.doc.vehicle_number.replace(/\s+/g, "").toUpperCase();
		const vnum = frm.doc.vehicle_number.toUpperCase();
		const r = await frappe.db.get_value("Vehicle", vnum, "custom_customer");
		const vc = r?.message?.custom_customer;
		if (vc && vc !== frm.doc.customer) {
			frappe.show_alert({
				message: __("Vehicle {0} belongs to {1}, not {2}.", [vnum, vc, frm.doc.customer]),
				indicator: "red",
			}, 6);
			frm.set_value("vehicle_number", "");
			_clearVehicleDetails(frm);
			frappe.validated = false;
		}
	},

});

function set_get_queries(frm){
	frm.fields_dict["chargeable_reason"].get_query = function (doc) {
			return {
				filters: {
					job_type: doc.task_type
				},
			};
		};
}

function _job_action_with_comment(frm, action, label, field) {
    let prompt_fields = [];

    if (["complete", "complete_direct"].includes(action)) {
        prompt_fields.push({
            fieldtype: "Link",
            fieldname: "branch",
            label: __("Branch"),
            options: "Customer Branch",
            reqd: 0,
            get_query: function() {
                return {
                    filters: {
                        customer: frm.doc.customer || ""
                    }
                };
            }
        });
    }

    prompt_fields.push({
        fieldtype: "Small Text",
        fieldname: "comment",
        label: label,
        reqd: 1
    });

    let d = frappe.prompt(
        prompt_fields,
        (values) => {
            _job_action(frm, action, values.comment, field, null, values.branch);
        },
        __(label),
        __("Submit")
    );

    if (["complete", "complete_direct"].includes(action) && d && d.fields_dict && d.fields_dict["branch"]) {
        d.fields_dict["branch"].get_query = function() {
            return {
                filters: {
                    customer: frm.doc.customer || ""
                }
            };
        };
    }
}

function _job_hold_action(frm) {
	const fields = [{
		fieldtype: "Small Text", fieldname: "comment", label: __("Hold Comment"), reqd: 1,
	}];


	fields.push({
		fieldtype: "Datetime", fieldname: "hold_until_date", label: __("Hold Until Date & Time"),
		// Frappe's datepicker expects a JavaScript Date object for min_date.
		reqd: 1, min_date: frappe.datetime.str_to_obj(frappe.datetime.now_datetime()),
		description: __("Select the date and time when the job should automatically reopen."),
	});

	frappe.prompt(fields, (values) => {
		_job_action(frm, "hold", values.comment, "hold_comment", values.hold_until_date);
	}, __("Put Job On Hold"), __("Submit"));
}

function _job_action(frm, action, comment, comment_field, hold_until_date, branch) {
	frappe.call({
		method: "fleet.fleet.doctype.job.job.job_action",
		args: { job: frm.doc.name, action, comment, comment_field, hold_until_date, branch },
		freeze: true,
		freeze_message: __("Updating…"),
		callback(r) {
			if (r.exc) return;
			frappe.show_alert({ message: r.message.msg, indicator: "green" }, 4);
			frm.reload_doc();
		},
	});
}

function _clearVehicleDetails(frm) {
	frm.set_value("make", "");
	frm.set_value("model", "");
	frm.set_value("color", "");
	frm.set_value("type", "");
}

function fetch_vehicle_details(frm) {
	const vehicle_number = frm.doc.vehicle_number;

	if (!vehicle_number) {
		_clearVehicleDetails(frm);
		return;
	}

	// const normalized = vehicle_number.replace(/\s+/g, "").toUpperCase();
	const normalized = vehicle_number.toUpperCase();

	frappe.db.get_value(
		"Vehicle",
		normalized,
		["name", "make", "model", "color", "custom_vehicle_type", "custom_customer"]
	).then(r => {
		// Bail if the field changed while the request was in flight
		if (frm.doc.vehicle_number !== normalized) return;

		const vehicle = r.message;
		const exists = !!(vehicle && vehicle.name);
		const task_type = frm.doc.task_type;   // read fresh from doc, not closure

		if (task_type === "Installation") {
			if (exists) {
				frappe.msgprint({
					title: __("Vehicle Already Registered"),
					message: __("Vehicle <b>{0}</b> is already in the system. Installation is only for new vehicles.", [normalized]),
					indicator: "red",
				});
				frm.set_value("vehicle_number", "");
				_clearVehicleDetails(frm);
			}
			// else: new vehicle — OK for Installation, nothing to fetch
		} else {
			if (exists) {
				if (vehicle.custom_customer && frm.doc.customer && vehicle.custom_customer !== frm.doc.customer) {
					frappe.msgprint({
						title: __("Customer Mismatch"),
						message: __("Vehicle <b>{0}</b> belongs to <b>{1}</b>, not <b>{2}</b>.", [normalized, vehicle.custom_customer, frm.doc.customer]),
						indicator: "red",
					});
					frm.set_value("vehicle_number", "");
					_clearVehicleDetails(frm);
					return;
				}
				frm.set_value("make", vehicle.make || "");
				frm.set_value("model", vehicle.model || "");
				frm.set_value("color", vehicle.color || "");
				frm.set_value("type", vehicle.custom_vehicle_type || "");
			} else {
				frappe.msgprint({
					title: __("Vehicle Not Found"),
					message: __("Vehicle <b>{0}</b> is not registered in the system.", [normalized]),
					indicator: "orange",
				});
				frm.set_value("vehicle_number", "");
				_clearVehicleDetails(frm);
			}
		}
	});
}
function go_to_chat(frm) {
	if (!frm.doc.assigned_technician) {
		frappe.msgprint(__("Technician is not assigned."));
		return;
	}

	frappe.db.get_value(
		"Employee",
		frm.doc.assigned_technician,
		"user_id"
	).then((r) => {
		const technician_user = r.message?.user_id;

		if (!technician_user) {
			frappe.msgprint(
				__("User ID is not linked with the assigned technician.")
			);
			return;
		}

		open_job_chat(
			technician_user,
			frm.doc.name,
			frm.doc.status
		);
	});
}

function open_job_chat(technician_user, job_name, job_status) {
	frappe.set_route("support-dashboard-chat");

	let attempts = 0;

	const wait_for_dashboard = setInterval(() => {
		attempts++;

		if (
			typeof fleet === "undefined" ||
			!fleet.support_dashboard_chat ||
			!fleet.support_dashboard_chat.instance
		) {
			if (attempts >= 50) {
				clearInterval(wait_for_dashboard);
			}
			return;
		}

		const instance = fleet.support_dashboard_chat.instance;

		if (!instance.technicians.length) {
			return;
		}

		clearInterval(wait_for_dashboard);

		const technician = instance.technicians.find(
			row => row.name === technician_user
		);

		if (!technician) {
			frappe.msgprint(
				__("Technician was not found in Support Dashboard.")
			);
			return;
		}

		const is_completed = job_status === "Completed";

		instance.show_completed_tasks = is_completed;

		$("#sd-show-completed-tasks")
			.prop("checked", is_completed);

		instance._select_technician(technician);

		wait_for_job(
			instance,
			job_name,
			technician.name
		);
	}, 100);
}

function render_vehicle_items(frm) {
	if (frm.doc.task_type === "Installation") {
		return;
	}
	const wrapper = frm.fields_dict.item_details.$wrapper;

	if (!frm.doc.vehicle_number) {
		wrapper.empty();
		return;
	}

	frappe.db.get_doc("Vehicle", frm.doc.vehicle_number).then((vehicle) => {
		const items = (vehicle.custom_vehicle_item || []).filter(
			(row) => row.status === "Installed"
		);

		if (!items.length) {
			wrapper.html(`
				<div class="text-muted">
					No installed vehicle items found.
				</div>
			`);
			return;
		}

		let rows = "";

		items.forEach((row, index) => {
			rows += `
				<tr>
					<td>${index + 1}</td>
					<td>${frappe.utils.escape_html(row.item_type || "")}</td>
					<td>${frappe.utils.escape_html(row.item || "")}</td>
					<td>${frappe.utils.escape_html(row.status || "")}</td>
					<td>${row.date ? frappe.datetime.str_to_user(row.date) : ""}</td>
				</tr>
			`;
		});

		wrapper.html(`
			<div style="margin-top: 10px;">
				<table class="table table-bordered">
					<thead>
						<tr>
							<th style="width: 60px;">No.</th>
							<th>Item Type</th>
							<th>Item</th>
							<th>Status</th>
							<th>Date</th>
						</tr>
					</thead>
					<tbody>
						${rows}
					</tbody>
				</table>
			</div>
		`);
	});
}


function wait_for_job(instance, job_name, technician) {
	let attempts = 0;

	const wait_for_jobs = setInterval(() => {
		attempts++;

		const job = instance.jobs.find(
			row => row.name === job_name
		);

		if (job) {
			clearInterval(wait_for_jobs);

			instance._select_job(job);
			return;
		}

		if (attempts >= 50) {
			clearInterval(wait_for_jobs);

			frappe.msgprint(
				__("Job was not found in Support Dashboard.")
			);
		}
	}, 100);
}

function render_vehicle_items(frm) {
	if (frm.doc.task_type === "Installation") {
		return;
	}
	const wrapper = frm.fields_dict.item_details.$wrapper;

	if (!frm.doc.vehicle_number) {
		wrapper.empty();
		return;
	}

	frappe.db.get_doc("Vehicle", frm.doc.vehicle_number).then((vehicle) => {
		const items = (vehicle.custom_vehicle_item || []).filter(
			(row) => row.status === "Installed"
		);

		if (!items.length) {
			wrapper.html(`
				<div class="text-muted">
					No installed vehicle items found.
				</div>
			`);
			return;
		}

		let rows = "";

		items.forEach((row, index) => {
			rows += `
				<tr>
					<td>${index + 1}</td>
					<td>${frappe.utils.escape_html(row.item_type || "")}</td>
					<td>${frappe.utils.escape_html(row.item || "")}</td>
					<td>${frappe.utils.escape_html(row.serial_no || "")}</td>
					<td>${frappe.utils.escape_html(row.status || "")}</td>
					<td>${row.date ? frappe.datetime.str_to_user(row.date) : ""}</td>
				</tr>
			`;
		});

		wrapper.html(`
			<div style="margin-top: 10px;">
				<table class="table table-bordered">
					<thead>
						<tr>
							<th style="width: 60px;">No.</th>
							<th>Item Type</th>
							<th>Item</th>
							<th>${__("Serial No")}</th>
							<th>Status</th>
							<th>Date</th>
						</tr>
					</thead>
					<tbody>
						${rows}
					</tbody>
				</table>
			</div>
		`);
	});
}


function set_item_lock(item, locked) {
	if (!item) return;

	frappe.db.set_value(
		"Item",
		item,
		"custom_is_locked",
		locked ? 1 : 0
	);
}

function render_job_images(frm) {
	const wrapper = frm.fields_dict.job_image?.$wrapper;

	if (!wrapper) {
		return;
	}

	wrapper.empty();

	const images = (frm.doc.job_images || [])
		.filter(row => row.image)
		.slice(0, 6);

	if (!images.length) {
		wrapper.html(`
			<div style="
				padding: 16px;
				text-align: center;
				color: #8d99a6;
				border: 1px dashed #d1d8dd;
				border-radius: 8px;
			">
				No job images available
			</div>
		`);
		return;
	}

	const cards = images.map((row) => {
		const image = frappe.utils.escape_html(row.image || "");
		const comment = frappe.utils.escape_html(row.comment || "");

		return `
			<div class="job-image-card">

				<a
					href="${image}"
					target="_blank"
					rel="noopener noreferrer"
					class="job-image-link"
				>
					<div class="job-image-thumbnail">
						<img
							src="${image}"
							alt="Job Image"
							loading="lazy"
						>
					</div>
				</a>

				<div class="job-image-comment">
					${comment
				? comment
				: '<span class="no-comment">No comment</span>'
			}
				</div>

			</div>
		`;
	}).join("");

	wrapper.html(`
		<style>

			/* Maximum 3 images per row */
			.job-image-grid {
				display: grid;
				grid-template-columns: repeat(3, minmax(0, 1fr));
				gap: 14px;
				width: 100%;
				align-items: start;
			}

			/* Card */
			.job-image-card {
				background: #ffffff;
				border: 1px solid #dfe3e8;
				border-radius: 10px;
				overflow: hidden;
				box-shadow: 0 1px 3px rgba(0, 0, 0, 0.06);
				min-width: 0;
			}

			.job-image-link {
				display: block;
				text-decoration: none;
			}

			/*
				Large image section.
				Only image area gets increased height.
			*/
			.job-image-thumbnail {
				width: 100%;
				height: 300px;
				background: #f5f7f9;
				display: flex;
				align-items: center;
				justify-content: center;
				overflow: hidden;
			}

			/*
				Contain = show complete image without cropping.
			*/
			.job-image-thumbnail img {
				width: 100%;
				height: 100%;
				object-fit: contain;
				display: block;
				transition: transform 0.2s ease;
			}

			.job-image-card:hover .job-image-thumbnail img {
				transform: scale(1.02);
			}

			/*
				Comment stays compact.
				No fixed/min height.
			*/
			.job-image-comment {
				padding: 8px 12px;
				font-size: 13px;
				line-height: 1.4;
				color: #36414c;
				word-break: break-word;
				background: #ffffff;
			}

			.no-comment {
				color: #9aa3ad;
				font-style: italic;
			}

			/* Tablet - 2 images per row */
			@media (max-width: 991px) {
				.job-image-grid {
					grid-template-columns: repeat(2, minmax(0, 1fr));
				}

				.job-image-thumbnail {
					height: 300px;
				}
			}

			/* Mobile - 1 image per row */
			@media (max-width: 575px) {
				.job-image-grid {
					grid-template-columns: 1fr;
				}

				.job-image-thumbnail {
					height: 320px;
				}
			}

		</style>

		<div class="job-image-grid">
			${cards}
		</div>
	`);
}

function _toggle_replace_against(frm) {
	if (frm._toggling_replace_against) return;
	frm._toggling_replace_against = true;
	try {
		const grid = frm.fields_dict.item_installed_removed && frm.fields_dict.item_installed_removed.grid;
		const $wrapper = frm.fields_dict.item_installed_removed && frm.fields_dict.item_installed_removed.$wrapper;
		const is_checkup = frm.doc.task_type === "Checkup";

		if ($wrapper) {
			$wrapper.toggleClass("hide-replace-against", !is_checkup);
		}

		if (!grid) return;

		if (!grid._fleet_columns_patched) {
			const setup_user_columns = grid.setup_user_defined_columns.bind(grid);
			grid.setup_user_defined_columns = function () {
				setup_user_columns();
				if (frm.doc.task_type !== "Checkup" || !this.user_defined_columns.length) return;
				const field = this.fields_map.replace_against;
				if (!field) return;
				this.user_defined_columns = this.user_defined_columns.filter(col => col.fieldname !== "replace_against");
				this.user_defined_columns.unshift(field);
			};
			grid._fleet_columns_patched = true;
		}

		if (is_checkup) {
			const field = grid.docfields.find(df => df.fieldname === "replace_against");
			if (field) grid.docfields = [field, ...grid.docfields.filter(df => df.fieldname !== "replace_against")];
		}

		// 1. Update docfield properties on the grid and meta
		grid.update_docfield_property("replace_against", "hidden", is_checkup ? 0 : 1);
		grid.update_docfield_property("replace_against", "in_list_view", is_checkup ? 1 : 0);

		const df_meta = frappe.meta.get_docfield("Job Item", "replace_against", frm.doc.name);
		if (df_meta) {
			df_meta.hidden = is_checkup ? 0 : 1;
			df_meta.in_list_view = is_checkup ? 1 : 0;
		}

		// 2. Handle user_defined_columns (from UserSettings GridView)
		if (!is_checkup) {
			if (grid.user_defined_columns && grid.user_defined_columns.length) {
				grid.user_defined_columns = grid.user_defined_columns.filter(
					col => col.fieldname !== "replace_against"
				);
			}
		} else {
			if (grid.user_defined_columns && grid.user_defined_columns.length) {
				const exists = grid.user_defined_columns.some(col => col.fieldname === "replace_against");
				if (!exists) {
					const col_df = (grid.docfields || []).find(d => d.fieldname === "replace_against")
						|| frappe.meta.get_docfield("Job Item", "replace_against");
					if (col_df) {
						col_df.hidden = 0;
						col_df.in_list_view = 1;
						col_df.columns = 2;
						grid.user_defined_columns.unshift(col_df);
					}
				}
			}
		}

		// 3. Rebuild visible columns if state changed
		const has_col = (grid.visible_columns || []).some(
			c => c[0] && c[0].fieldname === "replace_against"
		);

		if (is_checkup !== has_col || (is_checkup && grid.visible_columns?.[0]?.[0]?.fieldname !== "replace_against")) {
			grid.visible_columns = null;
			grid.setup_visible_columns();
			grid.reset_grid();
		}

		// 4. Force DOM visibility
		if (!is_checkup) {
			grid.wrapper.find('[data-fieldname="replace_against"]').hide();
		} else {
			grid.wrapper.find('[data-fieldname="replace_against"]').show();
		}
	} finally {
		frm._toggling_replace_against = false;
	}
}

function _toggle_removal_reason(frm) {
	if (frm._toggling_removal_reason) return;
	frm._toggling_removal_reason = true;
	try {
		const grid = frm.fields_dict.item_installed_removed && frm.fields_dict.item_installed_removed.grid;
		const $wrapper = frm.fields_dict.item_installed_removed && frm.fields_dict.item_installed_removed.$wrapper;
		const is_removal = frm.doc.task_type === "Removal";

		if ($wrapper) {
			$wrapper.toggleClass("hide-removal-reason", !is_removal);
		}

		if (!grid) return;

		// 1. Update docfield properties on the grid and meta
		["destination", "removal_reason"].forEach(fn => {
			grid.update_docfield_property(fn, "hidden", is_removal ? 0 : 1);
			grid.update_docfield_property(fn, "in_list_view", is_removal ? 1 : 0);

			const df_meta = frappe.meta.get_docfield("Job Item", fn, frm.doc.name);
			if (df_meta) {
				df_meta.hidden = is_removal ? 0 : 1;
				df_meta.in_list_view = is_removal ? 1 : 0;
			}
		});

		// 2. Handle user_defined_columns (from UserSettings GridView)
		if (!is_removal) {
			if (grid.user_defined_columns && grid.user_defined_columns.length) {
				grid.user_defined_columns = grid.user_defined_columns.filter(
					col => !["destination", "removal_reason"].includes(col.fieldname)
				);
			}
		} else {
			if (grid.user_defined_columns && grid.user_defined_columns.length) {
				["destination", "removal_reason"].forEach(fn => {
					const exists = grid.user_defined_columns.some(col => col.fieldname === fn);
					if (!exists) {
						const col_df = (grid.docfields || []).find(d => d.fieldname === fn)
							|| frappe.meta.get_docfield("Job Item", fn);
						if (col_df) {
							col_df.hidden = 0;
							col_df.in_list_view = 1;
							col_df.columns = fn === "destination" ? 2 : 3;
							grid.user_defined_columns.push(col_df);
						}
					}
				});
			}
		}

		// 3. Rebuild visible columns if state changed
		const has_col = (grid.visible_columns || []).some(
			c => c[0] && (c[0].fieldname === "removal_reason" || c[0].fieldname === "destination")
		);

		if (is_removal !== has_col) {
			grid.visible_columns = null;
			grid.setup_visible_columns();
			grid.reset_grid();
		}

		// 4. Force DOM visibility
		if (!is_removal) {
			grid.wrapper.find('[data-fieldname="removal_reason"], [data-fieldname="destination"]').hide();
		} else {
			grid.wrapper.find('[data-fieldname="removal_reason"], [data-fieldname="destination"]').show();
		}
	} finally {
		frm._toggling_removal_reason = false;
	}
}


