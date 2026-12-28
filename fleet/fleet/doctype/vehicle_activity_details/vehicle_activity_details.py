# Copyright (c) 2026, XBarq Technologies and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import getdate
from frappe.model.document import Document


class VehicleActivityDetails(Document):
	def validate(self):
		if self.get("gps_item") and self.vehicle and self.last_activity_date:
			from fleet.api.gps_activity_import import resolve_activity_sim

			if frappe.db.get_value("Item", self.gps_item, "custom_item_type") != "GPS Device":
				frappe.throw(_("GPS Item must be a GPS Device."))
			self.item = resolve_activity_sim(self.vehicle, self.gps_item, self.last_activity_date)
		if self.item and frappe.db.get_value("Item", self.item, "custom_item_type") != "SIM":
			frappe.throw(_("Vehicle activity can only be recorded for SIM items."))
		self.classification = get_activity_classification(self.item)
		if self.vehicle:
			customer = frappe.db.get_value("Vehicle", self.vehicle, "custom_customer")
			if self.customer and self.customer != customer:
				frappe.throw(_("Selected vehicle does not belong to this customer."))
			self.customer = customer
		if self.customer:
			self.customer_name = frappe.db.get_value("Customer", self.customer, "customer_name")
		if not self.vehicle or not self.item or not self.last_activity_date:
			return

		validate_sim_activity(self.vehicle, self.item, self.last_activity_date)

	def on_update(self):
		from fleet.api.classification_scheduler import sync_single_vehicle_classification_log
		from fleet.api.sim_activity import refresh_activity_log_dates

		if self.vehicle and self.last_activity_date:
			sync_single_vehicle_classification_log(self.vehicle, self.last_activity_date)
		refresh_activity_log_dates(self.vehicle, self.last_activity_date)
		before = self.get_doc_before_save()
		if before and (before.vehicle != self.vehicle or before.last_activity_date != self.last_activity_date):
			sync_single_vehicle_classification_log(before.vehicle, before.last_activity_date)
			refresh_activity_log_dates(before.vehicle, before.last_activity_date)

	def after_delete(self):
		from fleet.api.sim_activity import refresh_activity_log_dates

		refresh_activity_log_dates(self.vehicle, self.last_activity_date)


@frappe.whitelist(methods=["GET", "POST"])
@frappe.validate_and_sanitize_search_inputs
def get_vehicle_items(
	doctype: str,
	txt: str,
	searchfield: str,
	start: int,
	page_len: int,
	filters: dict,
) -> list:
	vehicle_name = filters.get("vehicle")
	if not vehicle_name:
		return []

	vehicle = frappe.get_doc("Vehicle", vehicle_name)
	vehicle.check_permission("read")
	if filters.get("customer") and vehicle.custom_customer != filters["customer"]:
		return []

	item_codes = [
		row.item for row in vehicle.get("custom_vehicle_item", [])
		if row.item and row.status == "Installed"
	]
	if not item_codes:
		return []
	item_type = "GPS Device" if filters.get("item_type") == "GPS Device" else "SIM"

	return frappe.get_list(
		"Item",
		filters={"name": ["in", item_codes], "custom_item_type": item_type},
		or_filters={"name": ["like", f"%{txt}%"], "item_name": ["like", f"%{txt}%"]},
		fields=["name", "item_name"],
		order_by="name",
		start=start,
		page_length=page_len,
		as_list=True,
	)


def validate_sim_activity(vehicle: str, item: str, activity_date) -> None:
	rows = frappe.get_all(
		"Vehicle Item",
		filters={"parent": vehicle, "parenttype": "Vehicle", "item": item},
		fields=["date_of_installation", "date_of_removal", "date", "status"],
	)
	activity_date = getdate(activity_date)
	installation_dates = []
	events = []
	for row in rows:
		installed_on = row.date_of_installation or (row.date if row.status == "Installed" else None)
		removed_on = row.date_of_removal or (row.date if row.status == "Removed" else None)
		if installed_on:
			installation_dates.append(getdate(installed_on))
			events.append((getdate(installed_on), 0, "Installed"))
		if removed_on:
			events.append((getdate(removed_on), 1, "Removed"))
	active_events = [event for event in events if event[0] <= activity_date]
	if active_events and max(active_events)[2] == "Installed":
		return
	if not installation_dates:
		frappe.throw(_("Installation date is missing for SIM {0} on vehicle {1}.").format(item, vehicle))
	if activity_date < min(installation_dates):
		frappe.throw(_("Last Activity Date cannot be before installation date {0} for SIM {1}.").format(
			frappe.format_value(min(installation_dates), {"fieldtype": "Date"}), item
		))
	frappe.throw(_("SIM {0} was not installed on vehicle {1} on the activity date.").format(item, vehicle))


def get_activity_classification(item: str) -> str:
	from fleet.api.sim_activity import get_sim_classifications

	return get_sim_classifications([item]).get(item, "") if item else ""
