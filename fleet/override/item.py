import frappe


def set_item_group_from_type(doc, method=None):
	from fleet.custom_py.sim_linked_device import validate_linked_device
	from fleet.custom_py.accessory_units import configure_item

	configure_item(doc)
	validate_linked_device(doc)
	if doc.get("custom_item_type") == "Services":
		if doc.get("is_stock_item"):
			frappe.throw(frappe._("Service items cannot maintain stock."))
		return
	if not doc.get("custom_item_type"):
		return
	group = doc.custom_item_type
	if frappe.db.get_value("Item Group", group, "is_group"):
		frappe.throw("Item Type must be a non-group Item Group.")
	doc.item_group = group
	if group == "SIM" and doc.brand and doc.custom_serial_no:
		doc.item_name = _get_item_name(doc, "S", doc.custom_serial_no)


def generate_item_details(doc, method=None):
	if frappe.flags.in_import:
		_inject_from_data_import(doc)
		if (frappe.flags.get("item_import_meta") or {}).get("skip_opening_stock"):
			# Master-only imports must not create stock or accounting vouchers.
			doc.opening_stock = 0
		_validate_import_columns(doc)
		doc.custom_current_warehouse = _get_store_warehouse()
	elif not getattr(doc, "custom_current_warehouse", None) and doc.get("item_defaults"):
		default_wh = doc.item_defaults[0].get("default_warehouse")
		if default_wh:
			doc.custom_current_warehouse = default_wh

	if not doc.custom_item_type or not doc.brand:
		return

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
	doc.item_name = _get_item_name(doc, current["prefix"], main_value)
	set_barcode(doc, main_value)


def _get_item_name(doc, prefix, serial):
	if (
		doc.custom_item_type == "SIM"
		and doc.custom_sim_type == "IOT"
		and doc.get("custom_linked_device")
		and doc.custom_linked_device != "GPS Device"
	):
		prefix = f"{prefix} {doc.custom_linked_device}"
	return f"{prefix} {doc.brand.split(' ')[0]} {serial[-9:]}"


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
    if doc.custom_item_type == "SIM" and doc.custom_sim_type == "IOT" and not doc.get("custom_linked_device"):
        doc.custom_linked_device = meta.get("custom_linked_device")
    if not doc.custom_country_code and meta.get("custom_country_code"):
        doc.custom_country_code = meta["custom_country_code"]


def _get_store_warehouse():
    from fleet.fleet.doctype.material_transfer.material_transfer import _get_material_transfer_warehouse_config

    return _get_material_transfer_warehouse_config()["store_warehouse"]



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
