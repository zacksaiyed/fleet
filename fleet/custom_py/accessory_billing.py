"""One non-stock service per chargeable installation, including removed units."""

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate

from fleet.custom_py.accessory_units import SERIES


def validate_rule(rule):
	service = rule.get("installation_service_item")
	if not cint(rule.installation_charge) or cint(rule.subscription_charge):
		frappe.throw(_("Enable only Installation on Item Group {0}.").format(rule.item_type))
	if not service or not frappe.db.exists(
		"Item", {"name": service, "disabled": 0, "is_stock_item": 0, "is_sales_item": 1}
	):
		frappe.throw(_("Select an active non-stock installation service for {0}.").format(rule.item_type))
	return service


def service_for(kind):
	settings = frappe.get_cached_doc("Fleet Billing Settings")
	for rule in settings.get("item_type_billing_rules", []):
		if rule.item_type == kind and kind in SERIES:
			return validate_rule(rule)
	frappe.throw(_("Configure the installation service in Fleet Billing Settings for {0}.").format(kind))


def _require_invoice_serial():
	if not frappe.db.has_column("Sales Invoice Item", "custom_accessory_serial_no"):
		frappe.throw(
			_("Sync the Fleet Accessory Serial No field on Sales Invoice Item before billing accessories.")
		)


def invoiced_events(vehicle, *, paid_only=False):
	_require_invoice_serial()
	rows = frappe.db.sql(
		"""SELECT i.custom_source_job, i.custom_accessory_serial_no
		FROM `tabSales Invoice Item` i JOIN `tabSales Invoice` s ON s.name=i.parent
		WHERE i.custom_vehicle=%s AND i.custom_accessory_serial_no IS NOT NULL
		AND s.docstatus<2 AND s.is_return=0
		AND (%s=0 OR (s.docstatus=1 AND s.status='Paid' AND s.outstanding_amount<=0))""",
		(vehicle, int(paid_only)),
	)
	return set(rows)


def pending_units(vehicle, end):
	units = [
		row
		for row in vehicle.get("custom_vehicle_item", [])
		if row.get("serial_no")
		and row.get("installation_job")
		and cint(row.get("is_chargeable"))
		and row.get("date_of_installation")
		and getdate(row.date_of_installation) <= getdate(end)
	]
	if not units:
		return []
	seen = invoiced_events(vehicle.name)
	pending = []
	for row in units:
		key = (row.installation_job, row.serial_no)
		if key not in seen:
			pending.append(row)
			seen.add(key)
	return pending


def validate_invoice(doc, method=None):
	events = {}
	services = None
	for line in doc.get("items") or []:
		serial, job = line.get("custom_accessory_serial_no"), line.get("custom_source_job")
		if line.item_code and frappe.get_cached_value("Item", line.item_code, "custom_item_type") in SERIES:
			frappe.throw(_("Company-owned accessories cannot be sold. Invoice the installation service."))
		if not serial:
			if line.get("custom_is_installation") or line.get("custom_is_subscription"):
				if services is None:
					services = {
						r.get("installation_service_item")
						for r in frappe.get_cached_doc("Fleet Billing Settings").get(
							"item_type_billing_rules", []
						)
						if r.item_type in SERIES and r.get("installation_service_item")
					}
				if line.item_code in services:
					frappe.throw(_("Accessory installation services require a job and serial number."))
			continue
		if not job or (job, serial) in events:
			frappe.throw(_("Provide a unique installation job and serial for each accessory charge."))
		if (
			not line.get("custom_vehicle")
			or not cint(line.get("custom_is_installation"))
			or cint(line.get("custom_is_subscription"))
			or cint(doc.get("update_stock"))
			or cint(doc.get("is_return"))
			or cint(line.get("custom_waived"))
			or flt(line.qty) != 1
			or flt(line.rate) <= 0
		):
			frappe.throw(_("Use one positive installation service charge per unit without updating stock."))
		events[job, serial] = line

	if events:
		_require_invoice_serial()
	checked_jobs = {}
	for (job, serial), line in sorted(events.items()):
		if job not in checked_jobs:
			checked_jobs[job] = frappe.db.get_value("Job", job, ["status", "customer"], as_dict=True)
		source = checked_jobs[job]
		if not source or source.status != "Completed" or not source.customer:
			frappe.throw(_("Accessory charges require a completed installation job."))
		if source.customer != doc.customer:
			from fleet.custom_py.billing import _resolve_branch_billing_customer, _resolve_customer_hierarchy

			target = frappe.get_doc("Customer", source.customer)
			_parties, customers, parent, _modes = _resolve_customer_hierarchy(target)
			vehicle = frappe.get_doc("Vehicle", line.custom_vehicle)
			party, _customer, _tpin = _resolve_branch_billing_customer(vehicle, customers, target, parent)
			if vehicle.custom_customer != source.customer or party != doc.customer:
				frappe.throw(
					_("Accessory charges must belong to the installation customer or its billing branch.")
				)
		# Serialize competing draft creations as well as submissions. A cancelled invoice frees the event.
		unit = frappe.db.get_value(
			"Vehicle Item",
			{"parent": line.custom_vehicle, "installation_job": job, "serial_no": serial, "is_chargeable": 1},
			["item_type", "date_of_installation"],
			as_dict=True,
			for_update=True,
		)
		if not unit or line.item_code != service_for(unit.item_type):
			frappe.throw(_("The installation service must match the vehicle, job and accessory serial."))
		if doc.get("custom_billing_end_date") and getdate(unit.date_of_installation) > getdate(
			doc.custom_billing_end_date
		):
			frappe.throw(_("Accessory installation is after the invoice period."))
		if frappe.db.sql(
			"""SELECT i.name FROM `tabSales Invoice Item` i JOIN `tabSales Invoice` s ON s.name=i.parent
			WHERE i.custom_source_job=%s AND i.custom_accessory_serial_no=%s
			AND s.name!=%s AND s.docstatus<2 AND s.is_return=0 LIMIT 1 FOR UPDATE""",
			(job, serial, doc.name or ""),
		):
			frappe.throw(_("A draft or submitted invoice already covers this installation."))
