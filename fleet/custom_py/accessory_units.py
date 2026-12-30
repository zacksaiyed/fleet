"""Company-owned accessory units use ERPNext Serial No as the custody record."""

import re
from collections import Counter
from contextvars import ContextVar

import frappe
from frappe import _
from frappe.utils import cint

SERIES = {"Panic Button": "PB_.#####", "Immobilizer": "IM-.###"}
# Only a Job's own synchronous workflow may move an installed unit.
moving_job = ContextVar("moving_job", default=None)


def configure_item(doc):
	kind = doc.get("custom_item_type")
	if not doc.is_new():
		before = doc.get_doc_before_save()
		if before and before.custom_item_type in SERIES and before.custom_item_type != kind:
			frappe.throw(_("Keep the original item type for serialized accessories."))
	if kind not in SERIES:
		return
	if doc.is_new():
		doc.is_stock_item = doc.has_serial_no = 1
		doc.serial_no_series = SERIES[kind]
		doc.is_sales_item = 0
	if doc.get("is_sales_item"):
		frappe.throw(_("Company-owned accessories cannot be sales items."))
	if (
		not doc.is_stock_item
		or not doc.has_serial_no
		or doc.serial_no_series != SERIES[kind]
		or doc.get("has_batch_no")
	):
		frappe.throw(_("Use serialized stock with series {0} for {1}.").format(SERIES[kind], kind))
	doc.custom_current_warehouse = None
	doc.custom_is_locked = 0


def _number_pattern(kind):
	prefix, width = SERIES[kind].split(".")
	return re.compile(re.escape(prefix) + rf"[0-9]{{{len(width)},}}")


def validate_numbers(kind, numbers):
	pattern = _number_pattern(kind)
	if (
		not numbers
		or any(not isinstance(n, str) or not pattern.fullmatch(n) for n in numbers)
		or len(set(numbers)) != len(numbers)
	):
		frappe.throw(_("Enter distinct serial numbers matching {0}.").format(SERIES[kind]))


def validate_bundle(doc, method=None):
	if doc.item_code and doc.get("entries"):
		kind = frappe.get_cached_value("Item", doc.item_code, "custom_item_type")
		if kind in SERIES:
			validate_numbers(kind, [r.serial_no for r in doc.entries])


def unit_key(row, field="item"):
	return getattr(row, field), getattr(row, "serial_no", None) or None


def stock_fields(row):
	if getattr(row, "serial_no", None):
		return {"serial_no": row.serial_no, "use_serial_batch_fields": 1}
	return {}


def vehicle_fields(row, job):
	if getattr(row, "serial_no", None):
		return {"serial_no": row.serial_no, "installation_job": job}
	return {}


def check_stock(row, warehouse, company, field="item"):
	stock = frappe.db.get_value(
		"Serial No",
		row.serial_no,
		["item_code", "warehouse", "company", "status"],
		as_dict=True,
		for_update=True,
	)
	if (
		not stock
		or stock.item_code != getattr(row, field)
		or stock.warehouse != warehouse
		or stock.company != company
		or stock.status != "Active"
	):
		frappe.throw(_("The selected serial is unavailable for this item, warehouse or company."))


def whole_item_filter(doctype):
	"""Exclude unit reservations from SKU lookups only once the child table stores serials."""
	clauses = {
		"Material Transfer Item": "AND COALESCE(mti.serial_no, '') = ''",
		"Job Item": "AND COALESCE(ji.serial_no, '') = ''",
	}
	clause = clauses[doctype]
	return clause if frappe.db.has_column(doctype, "serial_no") else ""


def _check_reservation(serial_no, job=None, transfer=None):
	# Current reads after locking Serial No also see claims committed while we waited.
	for query in (
		"""SELECT r.name FROM `tabJob Item` r JOIN `tabJob` j ON j.name=r.parent
		WHERE r.serial_no=%s AND j.name!=%s AND j.status NOT IN ('Cancelled','Completed')
		LIMIT 1 FOR UPDATE""",
		"""SELECT r.name FROM `tabSwap Items` r JOIN `tabJob` j ON j.name=r.parent
		WHERE r.serial_no=%s AND j.name!=%s AND j.status NOT IN ('Cancelled','Completed')
		LIMIT 1 FOR UPDATE""",
	):
		if frappe.db.sql(query, (serial_no, job or "")):
			frappe.throw(_("This serial is reserved by another job."))
	if frappe.db.sql(
		"""SELECT r.name FROM `tabMaterial Transfer Item` r JOIN `tabMaterial Transfer` m ON m.name=r.parent
		WHERE r.serial_no=%s AND m.name!=%s AND m.docstatus=0
		AND m.workflow_state IN ('Initiated','Approval Pending') LIMIT 1 FOR UPDATE""",
		(serial_no, transfer or ""),
	):
		frappe.throw(_("This serial is reserved by another material transfer."))


def _missing_serial_fields():
	return [
		dt
		for dt in ("Material Transfer Item", "Job Item", "Swap Items", "Vehicle Item")
		if not frappe.db.has_column(dt, "serial_no")
	]


def _require_serial_fields():
	missing = _missing_serial_fields()
	if missing:
		frappe.throw(
			_(
				"Ask a site administrator to sync the missing Serial No field on {0}, then reload the form."
			).format(", ".join(missing))
		)


def _selected(rows, field="item"):
	selected = {}
	for row in rows or []:
		item, serial = unit_key(row, field)
		kind = frappe.get_cached_value("Item", item, "custom_item_type") if item else None
		if kind not in SERIES:
			if serial:
				frappe.throw(_("Accessory serial numbers require a Panic Button or Immobilizer."))
			continue
		if not selected:
			_require_serial_fields()
		validate_numbers(kind, [serial])
		if serial in selected:
			frappe.throw(_("Select each accessory serial only once."))
		row.item_type = kind
		selected[serial] = row
	return selected


def _check_access(warehouses, serials):
	for doctype, names in (("Warehouse", warehouses), ("Serial No", serials)):
		for name in names:
			if not name or not frappe.has_permission(doctype, "read", doc=name):
				frappe.throw(
					_("You need access to the selected warehouses and serials."), frappe.PermissionError
				)


def _installed_on(serial):
	return frappe.db.get_value(
		"Vehicle Item", {"serial_no": serial, "status": "Installed"}, "parent", for_update=True
	)


def _match_replacements(job, rows):
	claimed = set()
	for row in job.item_installed_removed or []:
		old_item = row.get("replace_against")
		if (
			not old_item
			or row.installed_or_removed != "Installed"
			or frappe.get_cached_value("Item", old_item, "custom_item_type") not in SERIES
		):
			row.replace_against_serial_no = None
			continue
		number = row.get("replace_against_serial_no")
		candidates = [
			serial
			for serial, removed in rows.items()
			if removed.item == old_item and removed.installed_or_removed == "Removed"
		]
		if not number and len(candidates) == 1:
			number = candidates[0]
		if number not in candidates or number in claimed:
			frappe.throw(_("Choose a distinct removed serial for each accessory replacement."))
		row.replace_against_serial_no = number
		claimed.add(number)


def validate_job(job):
	if job.status == "Cancelled":
		return
	rows = _selected(job.item_installed_removed)
	if job.task_type == "Checkup":
		_match_replacements(job, rows)
	swaps = _selected(job.get("items"), "items") if job.task_type == "Swap" else {}
	if not rows and not swaps:
		return
	if job.task_type not in ("Installation", "Accessory", "Removal", "Swap", "Re-Installation", "Checkup"):
		frappe.throw(_("This job type cannot move serialized accessories."))
	from fleet.custom_py.permissions import job_has_permission

	before = job.get_doc_before_save()
	if not job_has_permission(job) or (before and not job_has_permission(before)):
		frappe.throw(_("This job is assigned to a different technician."), frappe.PermissionError)
	company = frappe.db.get_single_value("Global Defaults", "default_company")
	tech, customer = job.technician_warehouse, job.customer_warehouse
	serials = sorted(rows.keys() | swaps.keys())
	_check_access({tech, customer}, serials)
	for wh, field, owner in (
		(tech, "custom_employee", job.assigned_technician),
		(customer, "custom_customer_name", job.customer),
	):
		if (
			not owner
			or not company
			or not frappe.db.exists(
				"Warehouse", {"name": wh, field: owner, "company": company, "disabled": 0, "is_group": 0}
			)
		):
			frappe.throw(_("Job warehouses must match the technician, customer and stock company."))
	if (
		job.task_type != "Installation"
		and frappe.db.get_value("Vehicle", job.vehicle_number, "custom_customer") != job.customer
	):
		frappe.throw(_("Select a vehicle belonging to the job customer."))

	for serial in serials:
		row, swap = rows.get(serial), swaps.get(serial)
		if row:
			removal = row.installed_or_removed == "Removed"
			if (job.task_type in ("Swap", "Removal") and not removal) or (
				job.task_type in ("Installation", "Accessory", "Re-Installation") and removal
			):
				frappe.throw(_("Invalid accessory movement for this job type."))
			check_stock(row, customer if removal else tech, company)
		if swap:
			if swap.source not in ("Old Vehicle", "Technician") or (row and swap.source != "Old Vehicle"):
				frappe.throw(_("Select the correct accessory source on the swap."))
			removal = swap.source == "Old Vehicle"
			check_stock(swap, customer if removal else tech, company, "items")
		_check_reservation(serial, job=job.name)
		installed = _installed_on(serial)
		if (removal and (not installed or installed != job.vehicle_number)) or (not removal and installed):
			frappe.throw(_("Accessory installation does not match the selected vehicle and movement."))


@frappe.whitelist(methods=["GET"])
def transfer_options(item: str, warehouse: str):
	"""Suggest visible unassigned units. The transfer validates again under lock."""
	from fleet.custom_py.warehouse_company import global_stock_company

	if not (
		frappe.has_permission("Material Transfer", "create")
		or frappe.has_permission("Material Transfer", "write")
	):
		frappe.throw(_("You cannot edit material transfers."), frappe.PermissionError)
	_check_access([warehouse], [])
	company = global_stock_company()
	if frappe.db.get_value("Warehouse", warehouse, "company") != company:
		frappe.throw(_("Select a warehouse in the stock company."), frappe.PermissionError)
	items = frappe.get_list(
		"Item",
		filters={"name": item, "disabled": 0, "has_serial_no": 1, "custom_item_type": ["in", list(SERIES)]},
		fields=["name", "item_name", "brand", "custom_item_type"],
		limit=1,
	)
	if not items or items[0].custom_item_type not in SERIES:
		frappe.throw(_("Select a Panic Button or Immobilizer."))
	_require_serial_fields()
	visible = frappe.get_list(
		"Serial No",
		filters={"item_code": item, "warehouse": warehouse, "status": "Active", "company": company},
		pluck="name",
		order_by="creation asc, name asc",
	)
	pattern = _number_pattern(items[0].custom_item_type)
	visible = [number for number in visible if pattern.fullmatch(number)]
	blocked = _blocked_serials(visible)
	return {**items[0], "serials": [number for number in visible if number not in blocked]}


def _blocked_serials(visible, *, job=None, vehicle=None):
	# Query only permission-filtered names. Never return the reserving job, transfer or vehicle.
	blocked = set()
	if visible:
		blocked = {
			r[0]
			for r in frappe.db.sql(
				"""SELECT r.serial_no FROM `tabMaterial Transfer Item` r
			JOIN `tabMaterial Transfer` m ON m.name = r.parent
			WHERE r.serial_no IN %(serials)s AND m.docstatus = 0
			AND m.workflow_state IN ('Initiated', 'Approval Pending')
			UNION ALL
			SELECT r.serial_no FROM `tabJob Item` r JOIN `tabJob` j ON j.name = r.parent
			WHERE r.serial_no IN %(serials)s AND j.name != %(job)s AND j.status NOT IN ('Cancelled', 'Completed')
			UNION ALL
			SELECT r.serial_no FROM `tabSwap Items` r JOIN `tabJob` j ON j.name = r.parent
			WHERE r.serial_no IN %(serials)s AND j.name != %(job)s AND j.status NOT IN ('Cancelled', 'Completed')
			UNION ALL
			SELECT serial_no FROM `tabVehicle Item` WHERE serial_no IN %(serials)s AND status = 'Installed' AND parent != %(vehicle)s""",
				{"serials": tuple(visible), "job": job or "", "vehicle": vehicle or ""},
			)
		}
	return blocked


def validate_transfer(doc):
	rows = _selected(doc.items)
	if not rows or doc.workflow_state in ("Rejected", "Cancelled"):
		return
	job = moving_job.get()
	if (doc.job or None) != job:
		frappe.throw(_("Generate job transfers by completing the job."))
	warehouses = {doc.source}
	warehouses.update(r.warehouse if doc.purpose == "Material Return" else doc.target for r in rows.values())
	_check_access(warehouses, rows)
	roles = set(frappe.get_roles())
	if "Technician" in roles and not roles.intersection({"Support Team", "System Manager", "Administrator"}):
		from fleet.fleet.doctype.material_transfer.material_transfer import get_user_warehouse

		assigned = get_user_warehouse()
		if not assigned or assigned not in (doc.source, doc.target):
			frappe.throw(_("Transfer must involve your technician warehouse."), frappe.PermissionError)
	for serial, row in sorted(rows.items()):
		check_stock(row, doc.source, doc.company)
		_check_reservation(serial, job=job, transfer=doc.name)
		if not job and _installed_on(serial):
			frappe.throw(_("Remove the installed unit through a job before transferring it."))
	for item, qty in sorted(Counter(row.item for row in rows.values()).items()):
		if qty > 1:
			available = frappe.db.get_value(
				"Bin", {"item_code": item, "warehouse": doc.source}, "actual_qty", for_update=True
			)
			if (available or 0) < qty:
				frappe.throw(_("Insufficient stock for {0} in {1}.").format(item, doc.source))


def validate_vehicle(doc):
	"""Keep immutable installation history even when a unit is removed and later refitted."""
	if doc.flags.updated_from_job_document and moving_job.get():
		return

	def history(vehicle):
		return (
			{
				r.name: (
					r.item,
					r.item_type,
					r.serial_no,
					r.installation_job,
					r.status,
					str(r.date_of_installation or ""),
					str(r.date_of_removal or ""),
					cint(r.is_chargeable),
					cint(r.billed),
				)
				for r in vehicle.get("custom_vehicle_item") or []
				if r.get("serial_no") or r.get("installation_job")
			}
			if vehicle
			else {}
		)

	before = doc.get_doc_before_save()
	if history(before) != history(doc) or (
		before
		and before.custom_customer != doc.custom_customer
		and any(r.serial_no and r.status == "Installed" for r in before.get("custom_vehicle_item") or [])
	):
		frappe.throw(_("Use a job to change accessory installations."))
	for row in doc.get("custom_vehicle_item") or []:
		if (
			row.item
			and not row.serial_no
			and frappe.get_cached_value("Item", row.item, "custom_item_type") in SERIES
		):
			frappe.throw(_("Install serialized accessories through a job."))


def prevent_job_stock_cancel(doc, method=None):
	if doc.get("custom_job") and any(
		frappe.get_cached_value("Item", row.item_code, "custom_item_type") in SERIES for row in doc.items
	):
		frappe.throw(_("Use a removal or swap job to reverse the accessory assignment and stock together."))


def warehouse_serials(warehouse, rows, *, job=None, installed=None):
	"""Only offer serials the caller can read. A job can retain its own reservations."""
	from fleet.custom_py.warehouse_company import global_stock_company

	kinds = {
		r.get("item_code") or r.get("item"): r.get("item_type") for r in rows if r.get("item_type") in SERIES
	}
	result = {code: [] for code in kinds if code}
	if (
		not result
		or not warehouse
		or not frappe.has_permission("Warehouse", "read", doc=warehouse)
		or not frappe.has_permission("Serial No", "read")
	):
		return result
	if _missing_serial_fields():
		return result
	company = global_stock_company()
	if frappe.db.get_value("Warehouse", warehouse, "company") != company:
		return result
	filters = {
		"item_code": ["in", sorted(result)],
		"warehouse": warehouse,
		"company": company,
		"status": "Active",
	}
	if installed is not None:
		if not installed:
			return result
		filters["name"] = ["in", sorted(installed)]
	visible = frappe.get_list(
		"Serial No", filters=filters, fields=["name", "item_code"], order_by="creation, name"
	)
	blocked = _blocked_serials(
		[r.name for r in visible],
		job=job.name if job else None,
		vehicle=job.vehicle_number if installed is not None else None,
	)
	for serial in visible:
		if serial.name in blocked or not _number_pattern(kinds[serial.item_code]).fullmatch(serial.name):
			continue
		if installed is not None and installed.get(serial.name) != serial.item_code:
			continue
		result[serial.item_code].append(serial.name)
	return result


def job_options(doc):
	"""Available labels from the assigned technician and the exact vehicle only."""
	from fleet.custom_py.permissions import job_has_permission
	from fleet.custom_py.warehouse_company import global_stock_company

	if not job_has_permission(doc):
		frappe.throw(_("This job is assigned to a different technician."), frappe.PermissionError)
	_require_serial_fields()
	company = global_stock_company()
	result = {"technician": [], "vehicle": [], "selected": []}
	for source, warehouse, owner_field, owner in (
		("technician", doc.technician_warehouse, "custom_employee", doc.assigned_technician),
		("vehicle", doc.customer_warehouse, "custom_customer_name", doc.customer),
	):
		if source == "technician" and doc.task_type == "Removal":
			continue
		if source == "vehicle" and (
			not doc.vehicle_number or doc.task_type not in ("Checkup", "Removal", "Swap")
		):
			continue
		if (
			not owner
			or not warehouse
			or not frappe.db.exists(
				"Warehouse",
				{
					"name": warehouse,
					owner_field: owner,
					"company": company,
					"disabled": 0,
					"is_group": 0,
				},
			)
		):
			continue
		_check_access([warehouse], [])
		installed = None
		if source == "vehicle":
			if frappe.db.get_value("Vehicle", doc.vehicle_number, "custom_customer") != owner:
				frappe.throw(_("Select a vehicle belonging to the job customer."))
			installed = dict(
				frappe.db.get_values(
					"Vehicle Item",
					{
						"parent": doc.vehicle_number,
						"parenttype": "Vehicle",
						"status": "Installed",
						"serial_no": ["is", "set"],
					},
					["serial_no", "item"],
				)
			)
			codes = set(installed.values())
		else:
			codes = set(
				frappe.db.get_values(
					"Bin", {"warehouse": warehouse, "actual_qty": [">", 0]}, "item_code", pluck=True
				)
			)
		if not codes:
			continue
		items = frappe.get_list(
			"Item",
			filters={
				"name": ["in", sorted(codes)],
				"disabled": 0,
				"has_serial_no": 1,
				"custom_item_type": ["in", list(SERIES)],
			},
			fields=["name", "item_name", "brand", "custom_item_type"],
			order_by="name",
		)
		rows = [
			{
				"item": row.name,
				"item_name": row.item_name,
				"brand": row.brand,
				"item_type": row.custom_item_type,
			}
			for row in items
		]
		serials = warehouse_serials(warehouse, rows, job=doc, installed=installed)
		result[source] = [
			{**row, "serial_nos": serials[row["item"]]} for row in rows if serials.get(row["item"])
		]
	# Reopen by serial identity, including checkup removals and old-vehicle swaps.
	for row in doc.item_installed_removed or []:
		if row.get("serial_no") and frappe.has_permission("Serial No", "read", doc=row.serial_no):
			result["selected"].append(
				{
					"item": row.item,
					"serial_no": row.serial_no,
					"installed_or_removed": row.installed_or_removed,
					"replace_against_serial_no": row.get("replace_against_serial_no"),
				}
			)
	if doc.task_type == "Swap":
		for row in doc.get("items") or []:
			if row.get("serial_no") and frappe.has_permission("Serial No", "read", doc=row.serial_no):
				result["selected"].append(
					{
						"item": row.get("items"),
						"serial_no": row.serial_no,
						"source": row.source,
						"installed_or_removed": "Installed",
					}
				)
	return result


@frappe.whitelist(methods=["GET"])
def get_job_accessories(job: str):
	doc = frappe.get_doc("Job", job)
	doc.check_permission("read")
	return job_options(doc)


def expand_serial_rows(rows):
	"""Normalize a mobile multi-selection to the existing one-row-per-unit API."""
	expanded = []
	for row in rows:
		if isinstance(row, dict) and row.get("serial_no") is not None:
			if not isinstance(row["serial_no"], str):
				frappe.throw(_("Serial No must be a string."))
		if not isinstance(row, dict) or "serial_nos" not in row:
			expanded.append(row)
			continue
		code = row.get("item") or row.get("items") or row.get("item_code")
		numbers = row.get("serial_nos")
		if (
			not isinstance(code, str)
			or not code
			or not isinstance(numbers, list)
			or row.get("serial_no")
			or "qty" in row
		):
			frappe.throw(_("Send an item and a list of serial numbers without Qty."))
		kind = frappe.get_cached_value("Item", code, "custom_item_type")
		if kind not in SERIES:
			frappe.throw(_("Select serials only for Panic Buttons and Immobilizers."))
		validate_numbers(kind, numbers)
		values = {key: value for key, value in row.items() if key != "serial_nos"}
		expanded.extend({**values, "item": code, "serial_no": number} for number in numbers)
	return expanded


def verify_destination(rows, warehouse, company, field="item"):
	"""Stop the transaction if ERPNext posted a different unit than the one selected."""
	for row in rows:
		if getattr(row, "serial_no", None):
			check_stock(row, warehouse or row.warehouse, company, field)
