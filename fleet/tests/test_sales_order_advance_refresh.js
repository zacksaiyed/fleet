const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { test } = require("node:test");

const source = fs.readFileSync(path.join(__dirname, "../public/js/sales_order.js"), "utf8");

function setup() {
    const events = {};
    const fresh = [
        { item_code: "GPS", custom_vehicle: "CAR", custom_is_installation: 1, custom_advance_pricing_key: "fresh" },
        { item_code: "GPS", custom_vehicle: "CAR", custom_is_subscription: 1, custom_advance_pricing_key: "fresh" },
    ];
    const context = vm.createContext({
        frappe: {
            ui: { form: { on: (doctype, handlers) => { events[doctype] = handlers; } } },
            call: async () => ({ message: fresh }),
        },
        __: value => value,
    });
    vm.runInContext(source, context);
    vm.runInContext("add_installation_items = async (frm, rows) => { frm.doc.items.push(...rows); };", context);
    const manual = { item_code: "MANUAL" };
    const frm = {
        doc: {
            name: "ORDER-1", docstatus: 0, customer: "CUSTOMER", company: "COMPANY", currency: "USD",
            transaction_date: "2026-01-01", custom_billing_start_date: "2026-01-01",
            custom_advance_months: 1, custom_is_advance_payment: 1,
            custom_advance_vehicle_details: [{ vehicle: "CAR" }],
            items: [manual, { item_code: "GPS", custom_vehicle: "CAR", custom_is_installation: 1 }],
        },
        is_new: () => false, refresh_field() {}, dirty() {},
    };
    return { context, frm, manual, events };
}

test("advance refresh replaces unpriced installation rows and retains manual items", async () => {
    const { context, frm, manual } = setup();
    await context.get_table_subscription_charges(frm);
    assert.equal(frm.doc.items.length, 3);
    assert.equal(frm.doc.items[0], manual);
    assert.ok(frm.doc.items.slice(1).every(row => row.custom_advance_pricing_key === "fresh"));
    assert.equal(frm.__fleet_refreshing_subscription, false);
});

test("a changed company discards a late pricing response", async () => {
    const { context, frm } = setup();
    const original = frm.doc.items;
    context.frappe.call = async () => {
        frm.doc.company = "OTHER";
        return { message: [] };
    };
    await context.get_table_subscription_charges(frm);
    assert.equal(frm.doc.items, original);
});

test("enabling advance billing refreshes charges after defaults", async () => {
    const { context, frm, events } = setup();
    vm.runInContext(`
        const calls = [];
        update_get_vehicles_button = () => {};
        populate_advance_defaults = async () => { calls.push("defaults"); };
        get_table_subscription_charges = async () => { calls.push("charges"); };
        globalThis.calls = calls;
    `, context);
    await events["Sales Order"].custom_is_advance_payment(frm);
    assert.deepEqual(Array.from(context.calls), ["defaults", "charges"]);
});


test("changing the start date refreshes pricing after the end date", async () => {
    const { context, frm, events } = setup();
    vm.runInContext(`
        const calls = [];
        update_advance_period = async () => { calls.push("period"); };
        get_table_subscription_charges = async () => { calls.push("charges"); };
        globalThis.calls = calls;
    `, context);
    await events["Sales Order"].custom_billing_start_date(frm);
    assert.deepEqual(Array.from(context.calls), ["period", "charges"]);
});

test("a period change during pricing queues fresh rows and save waits for them", async () => {
    const { context, frm, events } = setup();
    let release;
    let started;
    const firstStarted = new Promise(resolve => { started = resolve; });
    let calls = 0;
    context.frappe.call = async ({ args }) => {
        calls++;
        if (calls === 1) {
            started();
            await new Promise(resolve => { release = resolve; });
        }
        return { message: [{ item_code: "GPS", custom_vehicle: "CAR", custom_is_subscription: 1,
            custom_advance_pricing_key: `months-${args.months}` }] };
    };
    const first = context.get_table_subscription_charges(frm);
    await firstStarted;
    frm.doc.custom_advance_months = 2;
    const second = context.get_table_subscription_charges(frm);
    let saved = false;
    const save = events["Sales Order"].before_save(frm).then(() => { saved = true; });
    await Promise.resolve();
    assert.equal(saved, false);
    release();
    await Promise.all([first, second, save]);
    assert.equal(calls, 2);
    assert.equal(frm.doc.items.at(-1).custom_advance_pricing_key, "months-2");
    assert.equal(saved, true);
});

test("one save waits for date setup before pricing is even queued", async () => {
    const { context, frm, events } = setup();
    let finishPeriod;
    let beginPeriod;
    const periodStarted = new Promise(resolve => { beginPeriod = resolve; });
    context.update_advance_period = async () => {
        beginPeriod();
        await new Promise(resolve => { finishPeriod = resolve; });
    };
    let dirtyAfterSave = false;
    let saved = false;
    frm.dirty = () => { if (saved) dirtyAfterSave = true; };
    const change = events["Sales Order"].custom_advance_months(frm);
    await periodStarted;
    const save = events["Sales Order"].before_save(frm).then(() => { saved = true; });
    await Promise.resolve();
    assert.equal(saved, false);
    finishPeriod();
    await Promise.all([change, save]);
    assert.ok(frm.doc.items.slice(1).every(row => row.custom_advance_pricing_key === "fresh"));
    assert.equal(saved, true);
    assert.equal(dirtyAfterSave, false);
});

test("adding Fleet charges restores Customer rate after Item Price triggers", async () => {
    const rows = [];
    const context = vm.createContext({
        frappe: {
            ui: { form: { on() {} } },
            model: { set_value: async (_doctype, name, field, value) => {
                const row = rows.find(row => row.name === name);
                if (typeof field === "object") Object.assign(row, field);
                else row[field] = value;
                if (field === "item_code" || typeof field === "object") row.rate = 250;
                if (typeof field === "object" && Object.hasOwn(field, "discount_percentage")) row.rate = field.rate;
            } },
        },
        __: value => value,
    });
    vm.runInContext(source, context);
    const frm = {
        doc: { items: rows, custom_is_advance_payment: 0, transaction_date: "2026-12-28" },
        add_child() {
            const row = { doctype: "Sales Order Item", name: String(rows.length) };
            rows.push(row);
            return row;
        },
        refresh_field() {}, cscript: { calculate_taxes_and_totals: async () => {} },
    };
    await context.add_installation_items(frm, [{ item_code: "GPS", custom_is_subscription: 1,
        qty: 1, rate: 500, custom_original_rate: 500, custom_final_rate: 500 }]);
    assert.equal(rows[0].rate, 500);
    assert.equal(rows[0].price_list_rate, 500);
});
