const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { test } = require("node:test");

function desk(controller, locals = {}) {
	const events = {};
	const frappe = {
		dom: {set_style() {}},
		ui: {form: {
			Controller: class {},
			on(doctype, handlers) { Object.assign(events[doctype] ||= {}, handlers); },
		}},
		provide() {},
		model: {set_value() {}},
	};
	const context = vm.createContext({
		frappe, locals, flt: Number, fleet: {}, cur_frm: {cscript: {}}, extend_cscript() {}, __: text => text,
	});
	const file = path.join(__dirname, "../fleet/doctype", controller, controller + ".js");
	vm.runInContext(fs.readFileSync(file, "utf8"), context);
	return {context, events, frappe};
}

test("a second Panic Button never sets or clears a shared Item lock", () => {
	const rows = ["PB_00001", "PB_00002"].map(serial_no => ({
		item: "PB", serial_no, name: serial_no, item_type: "Panic Button", installed_or_removed: "Installed",
	}));
	const frm = {doc: {task_type: "Accessory", status: "In Progress", item_installed_removed: rows}};
	const {events} = desk("job", {"Job Item": {PB_00002: rows[1]}});
	events["Job Item"].item(frm, "Job Item", "PB_00002");
	events["Job Item"].item_installed_removed_remove(frm, "Job Item", "PB_00002");
	assert.equal(rows[1].serial_no, "PB_00002");
});

test("transfer barcode adds distinct units and ignores a repeated scan", () => {
	const {context, frappe} = desk("material_transfer");
	const frm = {doc: {source: "Store", items: []}, refresh_field() {}};
	frappe.show_alert = () => {};
	frappe.call = ({method, callback}) => callback({
		message: method === "frappe.client.get_list" ? [{actual_qty: 2}] : null,
	});
	frappe.db = {get_value(dt, code, fields, callback) {callback({custom_item_type: "Panic Button"});}};
	frappe.model.add_child = doc => {
		const row = {name: doc.items.length};
		doc.items.push(row);
		return row;
	};
	frappe.model.set_value = async (dt, index, data) => Object.assign(frm.doc.items[index], data);
	for (const serial of ["PB_00001", "PB_00002", "PB_00002"]) {
		context.check_stock_and_add(frm, "PB", serial);
	}
	assert.deepEqual(frm.doc.items.map(r => r.serial_no), ["PB_00001", "PB_00002"]);
});

function accessoryPicker(purpose = "Material Issue") {
	const {context, frappe} = desk("material_transfer");
	let dialog;
	frappe.ui.Dialog = class {
		constructor(options) {
			dialog = this;
			Object.assign(this, options);
			this.fields = Object.fromEntries(options.fields.map(f => [f.fieldname, f]));
			this.values = {};
		}
		show() {}
		hide() { this.hidden = true; this.onhide(); }
		set_value(key, value) { this.values[key] = value; }
		get_value(key) { return this.values[key]; }
	};
	const messages = [];
	frappe.msgprint = message => messages.push(message);
	frappe.utils = {escape_html: value => value};
	frappe.call = async ({method, args, type}) => {
		if (method.endsWith("get_return_warehouse")) return {message: "Damage Warehouse"};
		assert.equal(type, "GET");
		assert.equal(args.warehouse, "Store");
		return {message: {
			name: args.item, item_name: args.item, custom_item_type: args.item === "PB" ? "Panic Button" : "Immobilizer",
			serials: args.item === "PB" ? ["PB_00003", "PB_00001", "PB_00002"] : ["IM-001", "IM-002"],
		}};
	};
	const frm = {
		doc: {source: "Store", company: "Company", purpose, items: []},
		fields_dict: {items: {grid: {is_editable: () => true}}},
		add_child(field, row) { this.doc[field].push(row); },
		refresh_field() {},
	};
	context.show_accessory_picker(frm);
	const select = async item => {
		dialog.set_value("item", item);
		await dialog.fields.item.onchange();
	};
	return {dialog, select, frm, messages, frappe};
}

test("Select by Qty skips rows already on the transfer and adds exactly the chosen units", async () => {
	const {dialog, select, frm} = accessoryPicker();
	const filters = dialog.fields.item.get_query().filters;
	assert.deepEqual(Array.from(filters.custom_item_type[1]), ["Panic Button", "Immobilizer"]);
	frm.doc.items.push({item: "PB", serial_no: "PB_00001"}, {item: "GPS"});
	await select("PB");
	assert.equal(dialog.values.available_qty, 2);
	dialog.values.qty = 2;
	dialog.fields.select_qty.click();
	await dialog.primary_action(dialog.values);
	assert.deepEqual(frm.doc.items.map(r => r.serial_no), ["PB_00001", undefined, "PB_00003", "PB_00002"]);
	assert.equal(dialog.hidden, true);
});

test("manual return selection applies one destination to the selected immobilizers", async () => {
	const {dialog, select, frm} = accessoryPicker("Material Return");
	await select("IM");
	assert.equal(dialog.fields.serials.get_data("002")[0].value, "IM-002");
	await dialog.primary_action({...dialog.values, qty: 1, serials: ["IM-002"], return_type: "Damage"});
	assert.equal(frm.doc.items.length, 1);
	assert.equal(frm.doc.items[0].warehouse, "Damage Warehouse");
	assert.equal(frm.doc.items[0].return_type, "Damage");
	assert.equal(frm.doc.items[0].serial_no, "IM-002");
});

test("invalid quantity, repeated serials, unavailable units and stale sources add nothing", async () => {
	const {dialog, select, frm, messages} = accessoryPicker();
	await select("PB");
	for (const qty of [0, -1, 1.2, 4]) {
		dialog.values.qty = qty;
		dialog.fields.select_qty.click();
	}
	for (const serials of [["PB_00001"], ["PB_00001", "PB_00001"], ["PB_00001", "IM-001"]]) {
		await dialog.primary_action({item: "PB", qty: 2, serials});
	}
	frm.doc.source = "Other";
	await dialog.primary_action({item: "PB", qty: 1, serials: ["PB_00001"]});
	assert.equal(messages.length, 8);
	assert.equal(frm.doc.items.length, 0);
});

test("changing items ignores a late response and clears previous selections", async () => {
	const {dialog, select, frappe} = accessoryPicker();
	const call = frappe.call;
	let finish;
	frappe.call = () => new Promise(resolve => { finish = resolve; });
	const pending = select("PB");
	frappe.call = call;
	await select("IM");
	finish({message: {name: "PB", serials: ["PB_00001"]}});
	await pending;
	assert.equal(dialog.fields.serials.get_data("")[0].value, "IM-001");
	assert.equal(dialog.values.serials.length, 0);
});

test("Job supports all six movement types with serial selections and no quantity input", async () => {
	const {context, frappe} = desk("job");
	const item = {item: "PB", item_type: "Panic Button", serial_nos: ["PB_00001", "PB_00002"]};
	let dialog;
	frappe.ui.Dialog = class {
		constructor(options) { dialog = this; Object.assign(this, options); }
		show() {}
		hide() { this.closed = true; }
		get_value() { return "1"; }
	};
	frappe.utils = {escape_html: s => s};
	frappe.call = async () => ({message: {technician: [item], vehicle: []}});
	frappe.msgprint = () => {};
	for (const [type, action] of [
		["Installation", "install"], ["Accessory", "install"], ["Checkup", "remove"],
		["Checkup", "install"], ["Removal", "remove"], ["Re-Installation", "install"],
		["Swap", "reuse"], ["Swap", "remove"], ["Swap", "install"],
	]) {
		const doc = {name: "JOB", task_type: type, item_installed_removed: [], items: [], removal_items: []};
		const frm = {doc, add_child(field, row) { doc[field].push(row); }, refresh_field() {}};
		assert.ok(context.job_accessory_actions(type).some(a => a.value === action));
		if (type === "Installation") {
			await context.show_job_accessories(frm);
			assert.ok(!dialog.fields.some(f => f.fieldname === "qty"));
			dialog.primary_action({choice: "1", serials: item.serial_nos});
			assert.equal(dialog.closed, true);
		} else {
			assert.ok(context.add_job_accessories(frm, action, item, item.serial_nos));
		}
		assert.equal(context.add_job_accessories(frm, action, item, item.serial_nos), false);
		const installed = type === "Swap" && action !== "remove" ? doc.items : doc.item_installed_removed;
		assert.deepEqual(installed.map(r => r.serial_no), item.serial_nos);
		assert.ok(installed.every(r => !("qty" in r)));
		if (action === "reuse") {
			assert.ok(doc.items.every(r => r.source === "Old Vehicle"));
			assert.deepEqual(doc.item_installed_removed.map(r => r.serial_no), item.serial_nos);
		}
		if (type === "Removal") assert.deepEqual(doc.removal_items.map(r => r.serial_no), item.serial_nos);
	}
});

test("invoice totals count chargeable installation units across pages, excluding waived and subscription rows", () => {
	const ctx = vm.createContext({frappe: {ui: {form: {on() {}}}}});
	vm.runInContext(fs.readFileSync(path.join(__dirname, "../public/js/sales_invoice.js"), "utf8"), ctx);
	const rows = Array.from({length: 52}, (_, i) => ({
		custom_accessory_serial_no: "PB_" + i, custom_is_installation: 1, qty: 1, rate: 10,
	}));
	rows.push({...rows[0], rate: 0}, {...rows[1], custom_waived: 1}, {custom_is_subscription: 1, qty: 3, rate: 10});
	assert.equal(ctx.fleet_installation_qty(rows), 52);
});
