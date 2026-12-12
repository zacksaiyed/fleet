import frappe


def set_item_group_from_type(doc, method=None):
	set_brand_billing_defaults(doc)
	if not doc.get("custom_item_type"):
		return
	group = doc.custom_item_type
	if frappe.db.get_value("Item Group", group, "is_group"):
		frappe.throw("Item Type must be a non-group Item Group.")
	doc.item_group = group


def set_brand_billing_defaults(doc):
	if not doc.is_new() and not doc.has_value_changed("brand"):
		return
	values = frappe.db.get_value(
		"Brand", doc.brand, ["custom_billing_price", "custom_price_currency"], as_dict=True
	) if doc.brand else {}
	doc.custom_default_billing_price = frappe.utils.flt((values or {}).get("custom_billing_price"))
	doc.custom_default_billing_currency = (values or {}).get("custom_price_currency")


def generate_item_details(doc, method=None):
	if frappe.flags.in_import:
		_inject_from_data_import(doc)
		_validate_import_columns(doc)
		doc.custom_current_warehouse = _get_store_warehouse()
	elif not getattr(doc, "custom_current_warehouse", None) and doc.get("item_defaults"):
		default_wh = doc.item_defaults[0].get("default_warehouse")
		if default_wh:
			doc.custom_current_warehouse = default_wh

	if not doc.custom_item_type or not doc.brand:
		return

	brand_first = doc.brand.split(" ")[0]

	config = {
		"SIM": {
			"field": "custom_serial_no",
			"prefix": "S"
		},
		"GPS Device": {
			"field": "custom_imei_no",
			"prefix": "G"
		},
		"Fuel Sensor": {
			"field": "custom_sensor_unique_number",
			"prefix": "F"
		},
		"Temperature": {
			"field": "custom_temperature_serial_number",
			"prefix": "T"
		},
		"Dashcam": {
			"field": "custom_dashcam_unique_number",
			"prefix": "D"
		}
	}

	current = config.get(doc.custom_item_type)
	if not current:
		return

	if frappe.flags.in_import:
		# CSV has item_code as the unique identifier — copy it to the specific field
		main_value = doc.item_code
		if main_value:
			setattr(doc, current["field"], main_value)
	else:
		main_value = getattr(doc, current["field"], None)

	if not main_value:
		return

	doc.item_code = main_value
	doc.item_name = f"{current['prefix']} {brand_first} {main_value[-9:]}"
	set_barcode(doc, main_value)


def _validate_import_columns(doc):
	item_type = doc.custom_item_type
	if not item_type or item_type == "SIM":
		return

	sim_only = {
		"custom_mobile_number": "Mobile Number",
		"custom_activation_date": "Activation Date",
		"custom_sim_type": "SIM Type",
		"custom_serial_no": "SIM Serial Number",
	}

	for field, label in sim_only.items():
		if getattr(doc, field, None):
			frappe.throw(
				f"<b>{label}</b> column is not required for Item Type <b>{item_type}</b>. "
				f"Please remove it from your CSV/sheet."
			)


def _inject_from_data_import(doc):
    """Use only metadata bound to the current import by its worker."""
    meta = frappe.flags.get("item_import_meta")
    if not meta:
        return

    if not doc.custom_item_type and meta.get("custom_item_type"):
        doc.custom_item_type = meta["custom_item_type"]
        
    if not doc.brand and meta.get("custom_brand"):
        doc.brand = meta["custom_brand"]
    if not doc.custom_sim_type and meta.get("custom_sim_type"):
        doc.custom_sim_type = meta["custom_sim_type"]
    if not doc.custom_country_code and meta.get("custom_country_code"):
        doc.custom_country_code = meta["custom_country_code"]


def _get_store_warehouse():
	wh = frappe.db.get_value("Warehouse", {"warehouse_name": "Stores", "disabled": 0}, "name")
	if wh:
		return wh
	company = frappe.defaults.get_global_default("company")
	abbr = frappe.db.get_value("Company", company, "abbr") if company else "FT"
	return f"Stores - {abbr}"


def set_barcode(doc, barcode_value):
	if not barcode_value:
		return

	existing = [row for row in doc.barcodes if row.barcode == barcode_value]
	if existing:
		return

	# Remove auto-generated rows (no barcode_type)
	doc.barcodes = [
		row for row in doc.barcodes if row.barcode_type
	]

	doc.append("barcodes", {
		"barcode": barcode_value,
		"barcode_type": "",
		"uom": "Nos"
	})


def on_item_update(doc, method=None):
    # Item overrides do not change Brand or Customer prices.
    pass


def on_brand_update(doc, method=None):
    new_price = frappe.utils.flt(doc.custom_billing_price)
    if new_price < 0:
        frappe.throw(frappe._("Brand billing price cannot be negative."))

    old_doc = doc.get_doc_before_save()
    old_price = frappe.utils.flt(old_doc.get("custom_billing_price")) if old_doc else 0

    if old_doc and old_price == new_price and old_doc.get("custom_price_currency") == doc.get("custom_price_currency"):
        return

    items = frappe.get_all("Item", filters={"brand": doc.name}, fields=["name"])
    for item in items:
        frappe.db.set_value("Item", item.name, {"custom_default_billing_price": new_price, "custom_default_billing_currency": doc.get("custom_price_currency") or "ZMW"}, update_modified=False)

    for model in frappe.get_all("Item Model", filters={"brand": doc.name}, pluck="name"):
        frappe.db.set_value("Item Model", model, {
            "price": new_price, "price_currency": doc.get("custom_price_currency") or "ZMW",
        }, update_modified=False)

    sync_component_price_to_customers(
        doc.name, new_price, old_price, doc.get("custom_price_currency"), old_doc.get("custom_price_currency") if old_doc else None
    )


def sync_component_price_to_customers(brand, new_price, old_price=0, currency=None, old_currency=None):
    if not brand or new_price < 0:
        return

    from fleet.custom_py.customer_custom import create_history_log

    rows = frappe.get_all(
        "Customer Component Price",
        filters={"brand": brand, "parenttype": "Customer"},
        fields=["name", "parent", "customer_price", "price_currency", "effective_from", "effective_to"],
    )
    for row in rows:
        values = {"default_price": new_price, "default_price_currency": currency}
        customer_price = frappe.utils.flt(row.customer_price)
        follows_brand = not customer_price or (
            old_price > 0 and customer_price == old_price and row.price_currency == old_currency
        )
        if follows_brand and (customer_price != new_price or row.price_currency != currency):
            values.update({"customer_price": new_price, "price_currency": currency})
            create_history_log(row.parent, brand, new_price, row.effective_from, row.effective_to, currency)
        frappe.db.set_value("Customer Component Price", row.name, values)
