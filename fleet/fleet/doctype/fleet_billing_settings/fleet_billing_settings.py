# Copyright (c) 2026, XBarq Technologies and contributors
# For license information, please see license.txt

import frappe
from math import isfinite
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt


class FleetBillingSettings(Document):
	def validate(self):
		self.validate_default_advance_months()
		self.validate_cutoff_days()
		self.validate_suspension_threshold_percent()
		self.validate_vat_rate()
		self.validate_item_type_rules()
		from fleet.custom_py.subscription_rates import validate_customer_rates

		validate_customer_rates(self, fieldname="subscription_rates")

	def validate_default_advance_months(self):
		if self.default_advance_months is None:
			self.default_advance_months = 3

		if self.default_advance_months < 1 or self.default_advance_months > 12:
			frappe.throw(_("Default Advance Months must be between 1 and 12."))

	def validate_cutoff_days(self):
		if self.default_installation_cutoff_day is None:
			self.default_installation_cutoff_day = 15

		if self.default_active_status_cutoff_day is None:
			self.default_active_status_cutoff_day = 15

		if (
			self.default_installation_cutoff_day < 1
			or self.default_installation_cutoff_day > 31
		):
			frappe.throw(_("Default Installation Cutoff Day must be between 1 and 31."))

		if (
			self.default_active_status_cutoff_day < 1
			or self.default_active_status_cutoff_day > 31
		):
			frappe.throw(_("Default Active Status Cutoff Day must be between 1 and 31."))

	def validate_suspension_threshold_percent(self):
		if self.default_suspension_threshold_percent is None:
			return

		if (
			self.default_suspension_threshold_percent < 0
			or self.default_suspension_threshold_percent > 100
		):
			frappe.throw(_("Default Suspension Threshold Percent must be between 0 and 100."))

	def validate_vat_rate(self):
		if self.default_vat_rate is None:
			return

		if self.default_vat_rate < 0 or self.default_vat_rate > 100:
			frappe.throw(_("Default VAT Rate must be between 0 and 100."))

	def validate_item_type_rules(self):
		from fleet.custom_py.accessory_billing import validate_rule
		from fleet.custom_py.accessory_units import SERIES

		seen = set()
		for row in self.get("item_type_billing_rules", []):
			if any(not isfinite(flt(row.get(field))) or flt(row.get(field)) < 0
				for field in ("local1", "local0", "usd1", "usd0")):
				frappe.throw(_("Subscription rates must be finite numbers greater than or equal to zero."))
			if (row.item_type or "").casefold() in seen:
				frappe.throw(_("Item Type {0} is listed more than once in billing rules.").format(row.item_type))
			if frappe.db.get_value("Item Group", row.item_type, "is_group"):
				frappe.throw(_("Billing rules must use a non-group Item Type: {0}.").format(row.item_type))
			group = frappe.db.get_value("Item Group", row.item_type,
				["custom_is_installation", "custom_is_subscription"], as_dict=True)
			if group:
				row.installation_charge = group.custom_is_installation
				row.subscription_charge = group.custom_is_subscription
			if row.item_type in SERIES:
				validate_rule(row)
			seen.add((row.item_type or "").casefold())
