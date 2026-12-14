# Copyright (c) 2026, XBarq Technologies and contributors
# For license information, please see license.txt

# import frappe
# from frappe.model.document import Document


# class BillingAuditLog(Document):
# 	pass


# import json
# import frappe
# from frappe.model.document import Document
# from frappe.utils import now_datetime


# class BillingAuditLog(Document):
# 	pass


# def log_billing_event(
# 	reference_doctype,
# 	reference_name,
# 	event_type,
# 	old_value=None,
# 	new_value=None,
# 	remarks=None,
# 	performed_by=None,
# ):
# 	if isinstance(old_value, (dict, list)):
# 		old_value = json.dumps(old_value, default=str, indent=2)
# 	if isinstance(new_value, (dict, list)):
# 		new_value = json.dumps(new_value, default=str, indent=2)

# 	doc = frappe.get_doc(
# 		{
# 			"doctype": "Billing Audit Log",
# 			"reference_doctype": reference_doctype,
# 			"reference_name": reference_name,
# 			"event_type": event_type,
# 			"old_value": old_value,
# 			"new_value": new_value,
# 			"performed_by": performed_by or frappe.session.user,
# 			"performed_on": now_datetime(),
# 			"remarks": remarks,
# 		}
# 	)
# 	doc.insert(ignore_permissions=True)


# def on_sales_invoice_after_insert(doc, method=None):
# 	log_billing_event(
# 		reference_doctype="Sales Invoice",
# 		reference_name=doc.name,
# 		event_type="Sales Invoice Created",
# 		new_value={"customer": doc.customer, "grand_total": doc.grand_total},
# 	)


# def on_sales_invoice_submit(doc, method=None):
# 	log_billing_event(
# 		reference_doctype="Sales Invoice",
# 		reference_name=doc.name,
# 		event_type="Sales Invoice Submitted",
# 		old_value="Draft",
# 		new_value="Submitted",
# 	)


# def on_sales_invoice_update(doc, method=None):
# 	if doc.is_new():
# 		return

# 	before = doc.get_doc_before_save()
# 	if not before:
# 		return

# 	old_status = before.get("custom_billing_review_status")
# 	new_status = doc.get("custom_billing_review_status")
# 	if old_status != new_status and new_status == "Approved":
# 		log_billing_event(
# 			reference_doctype="Sales Invoice",
# 			reference_name=doc.name,
# 			event_type="Sales Invoice Approved",
# 			old_value=old_status,
# 			new_value=new_status,
# 		)



# import json
# import frappe
# from frappe.model.document import Document
# from frappe.utils import now_datetime


# class BillingAuditLog(Document):
# 	pass


# def log_billing_event(
# 	reference_doctype,
# 	reference_name,
# 	event_type,
# 	old_value=None,
# 	new_value=None,
# 	remarks=None,
# 	performed_by=None,
# ):
# 	if isinstance(old_value, (dict, list)):
# 		old_value = json.dumps(old_value, default=str, indent=2)
# 	if isinstance(new_value, (dict, list)):
# 		new_value = json.dumps(new_value, default=str, indent=2)

# 	doc = frappe.get_doc(
# 		{
# 			"doctype": "Billing Audit Log",
# 			"reference_doctype": reference_doctype,
# 			"reference_name": reference_name,
# 			"event_type": event_type,
# 			"old_value": old_value,
# 			"new_value": new_value,
# 			"performed_by": performed_by or frappe.session.user,
# 			"performed_on": now_datetime(),
# 			"remarks": remarks,
# 		}
# 	)
# 	doc.insert(ignore_permissions=True)


# def on_sales_invoice_after_insert(doc, method=None):
# 	log_billing_event(
# 		reference_doctype="Sales Invoice",
# 		reference_name=doc.name,
# 		event_type="Sales Invoice Created",
# 		new_value={"customer": doc.customer, "grand_total": doc.grand_total},
# 	)


# def on_sales_invoice_submit(doc, method=None):
# 	log_billing_event(
# 		reference_doctype="Sales Invoice",
# 		reference_name=doc.name,
# 		event_type="Sales Invoice Submitted",
# 		old_value="Draft",
# 		new_value="Submitted",
# 	)


# def on_sales_invoice_update(doc, method=None):
# 	if doc.is_new():
# 		return

# 	before = doc.get_doc_before_save()
# 	if not before:
# 		return

# 	# 1. Sales Invoice Approved
# 	old_status = before.get("custom_billing_review_status")
# 	new_status = doc.get("custom_billing_review_status")
# 	if old_status != new_status and new_status == "Approved":
# 		log_billing_event(
# 			reference_doctype="Sales Invoice",
# 			reference_name=doc.name,
# 			event_type="Sales Invoice Approved",
# 			old_value=old_status,
# 			new_value=new_status,
# 		)

# 	# 2. Line Added & Line Removed
# 	_track_line_changes(doc, before)


# def _get_item_snapshot(row):
# 	return {
# 		"item_code": row.item_code,
# 		"item_name": row.item_name,
# 		"barcode": row.get("barcode"),
# 		"custom_vehicle": row.get("custom_vehicle"),
# 		"custom_vehicle_type": row.get("custom_vehicle_type"),
# 		"custom_billing_month_label": row.get("custom_billing_month_label"),
# 		"custom_billing_decision": row.get("custom_billing_decision"),
# 		"custom_is_subscription": row.get("custom_is_subscription"),
# 		"custom_is_installation": row.get("custom_is_installation"),
# 		"custom_is_component": row.get("custom_is_component"),
# 		"custom_included": row.get("custom_included"),
# 		"qty": row.qty,
# 		"rate": row.rate,
# 		"amount": row.amount,
# 		"base_net_amount": row.base_net_amount,
# 		"income_account": row.get("income_account"),
# 	}


# def _track_line_changes(doc, before):
# 	old_items = {row.name: row for row in (before.items or [])}
# 	new_items = {row.name: row for row in (doc.items or [])}

# 	# 1. Line Added & Soft-Removed Lines (custom_is_removed)
# 	for name, row in new_items.items():
# 		if name not in old_items:
# 			log_billing_event(
# 				reference_doctype="Sales Invoice",
# 				reference_name=doc.name,
# 				event_type="Line Added",
# 				new_value=_get_item_snapshot(row),
# 				remarks=row.get("custom_comment"),
# 			)
# 			continue

# 		old_row = old_items[name]
# 		if not old_row.get("custom_is_removed") and row.get("custom_is_removed"):
# 			old_data = _get_item_snapshot(old_row)
# 			old_data["custom_is_removed"] = 0

# 			new_data = _get_item_snapshot(row)
# 			new_data["custom_is_removed"] = 1

# 			log_billing_event(
# 				reference_doctype="Sales Invoice",
# 				reference_name=doc.name,
# 				event_type="Line Removed",
# 				old_value=old_data,
# 				new_value=new_data,
# 				remarks=row.get("custom_comment"),
# 			)

# 	# 2. Hard-Deleted Rows from Items Table
# 	for name, old_row in old_items.items():
# 		if name not in new_items:
# 			log_billing_event(
# 				reference_doctype="Sales Invoice",
# 				reference_name=doc.name,
# 				event_type="Line Removed",
# 				old_value=_get_item_snapshot(old_row),
# 				remarks=old_row.get("custom_comment"),
# 			)

# import json
# import frappe
# from frappe.model.document import Document
# from frappe.utils import flt, now_datetime


# class BillingAuditLog(Document):
# 	pass


# def log_billing_event(
# 	reference_doctype,
# 	reference_name,
# 	event_type,
# 	old_value=None,
# 	new_value=None,
# 	remarks=None,
# 	performed_by=None,
# ):
# 	if isinstance(old_value, (dict, list)):
# 		old_value = json.dumps(old_value, default=str, indent=2)
# 	if isinstance(new_value, (dict, list)):
# 		new_value = json.dumps(new_value, default=str, indent=2)

# 	doc = frappe.get_doc(
# 		{
# 			"doctype": "Billing Audit Log",
# 			"reference_doctype": reference_doctype,
# 			"reference_name": reference_name,
# 			"event_type": event_type,
# 			"old_value": old_value,
# 			"new_value": new_value,
# 			"performed_by": performed_by or frappe.session.user,
# 			"performed_on": now_datetime(),
# 			"remarks": remarks,
# 		}
# 	)
# 	doc.insert(ignore_permissions=True)


# def on_sales_invoice_after_insert(doc, method=None):
# 	log_billing_event(
# 		reference_doctype="Sales Invoice",
# 		reference_name=doc.name,
# 		event_type="Sales Invoice Created",
# 		new_value={"customer": doc.customer, "grand_total": doc.grand_total},
# 	)


# def on_sales_invoice_submit(doc, method=None):
# 	log_billing_event(
# 		reference_doctype="Sales Invoice",
# 		reference_name=doc.name,
# 		event_type="Sales Invoice Submitted",
# 		old_value="Draft",
# 		new_value="Submitted",
# 	)


# def on_sales_invoice_update(doc, method=None):
# 	if doc.is_new():
# 		return

# 	before = doc.get_doc_before_save()
# 	if not before:
# 		return

# 	_track_invoice_level_changes(doc, before)
# 	_track_item_level_changes(doc, before)


# def _is_system_additional_charge(row):
# 	return bool(row.get("custom_is_additional_charge")) or row.item_code == "Additional Service Charge"


# def _get_item_snapshot(row):
# 	return {
# 		"item_code": row.item_code,
# 		"item_name": row.item_name,
# 		"barcode": row.get("barcode"),
# 		"custom_vehicle": row.get("custom_vehicle"),
# 		"custom_vehicle_type": row.get("custom_vehicle_type"),
# 		"custom_billing_month_label": row.get("custom_billing_month_label"),
# 		"custom_billing_decision": row.get("custom_billing_decision"),
# 		"custom_is_subscription": row.get("custom_is_subscription"),
# 		"custom_is_installation": row.get("custom_is_installation"),
# 		"custom_is_component": row.get("custom_is_component"),
# 		"custom_included": row.get("custom_included"),
# 		"qty": row.qty,
# 		"rate": row.rate,
# 		"amount": row.amount,
# 		"base_net_amount": row.base_net_amount,
# 		"income_account": row.get("income_account"),
# 	}


# def _track_invoice_level_changes(doc, before):
# 	# 1. Sales Invoice Approved
# 	old_status = before.get("custom_billing_review_status")
# 	new_status = doc.get("custom_billing_review_status")
# 	if old_status != new_status and new_status == "Approved":
# 		log_billing_event(
# 			reference_doctype="Sales Invoice",
# 			reference_name=doc.name,
# 			event_type="Sales Invoice Approved",
# 			old_value=old_status,
# 			new_value=new_status,
# 		)

# 	# 2. Invoice-level Discount Modified
# 	if flt(doc.discount_amount) != flt(before.discount_amount) or flt(
# 		doc.additional_discount_percentage
# 	) != flt(before.additional_discount_percentage):
# 		log_billing_event(
# 			reference_doctype="Sales Invoice",
# 			reference_name=doc.name,
# 			event_type="Discount Modified",
# 			old_value={
# 				"discount_percentage": before.additional_discount_percentage,
# 				"discount_amount": before.discount_amount,
# 			},
# 			new_value={
# 				"discount_percentage": doc.additional_discount_percentage,
# 				"discount_amount": doc.discount_amount,
# 			},
# 		)

# 	# 3. Advance Applied
# 	if flt(doc.total_advance) != flt(before.total_advance) and flt(doc.total_advance) > 0:
# 		log_billing_event(
# 			reference_doctype="Sales Invoice",
# 			reference_name=doc.name,
# 			event_type="Advance Applied",
# 			old_value=before.total_advance,
# 			new_value=doc.total_advance,
# 		)


# def _track_item_level_changes(doc, before):
# 	old_items = {
# 		row.name: row for row in (before.items or []) if not _is_system_additional_charge(row)
# 	}
# 	new_items = {
# 		row.name: row for row in (doc.items or []) if not _is_system_additional_charge(row)
# 	}

# 	for name, row in new_items.items():
# 		# 1. Line Added
# 		if name not in old_items:
# 			log_billing_event(
# 				reference_doctype="Sales Invoice",
# 				reference_name=doc.name,
# 				event_type="Line Added",
# 				new_value=_get_item_snapshot(row),
# 				remarks=row.get("custom_comment"),
# 			)
# 			continue

# 		old_row = old_items[name]
# 		item_label = f"{row.item_code} ({row.get('custom_vehicle') or row.idx})"

# 		# 2. Component Waived / Subscription Waived / Subscription Re-enabled
# 		old_waived = bool(old_row.get("custom_waived")) or old_row.get("custom_billing_decision") == "Waived"
# 		new_waived = bool(row.get("custom_waived")) or row.get("custom_billing_decision") == "Waived"

# 		if old_waived != new_waived:
# 			if new_waived:
# 				event = "Component Waived" if row.get("custom_is_component") else "Subscription Waived"
# 			else:
# 				event = "Subscription Re-enabled"

# 			log_billing_event(
# 				reference_doctype="Sales Invoice",
# 				reference_name=doc.name,
# 				event_type=event,
# 				old_value={
# 					"item": item_label,
# 					"custom_vehicle": row.get("custom_vehicle"),
# 					"custom_billing_decision": old_row.get("custom_billing_decision"),
# 					"custom_waived": old_row.get("custom_waived"),
# 					"rate": old_row.rate,
# 				},
# 				new_value={
# 					"item": item_label,
# 					"custom_vehicle": row.get("custom_vehicle"),
# 					"custom_billing_decision": row.get("custom_billing_decision"),
# 					"custom_waived": row.get("custom_waived"),
# 					"rate": row.rate,
# 				},
# 				remarks=row.get("custom_waiver_reason") or row.get("custom_comment"),
# 			)
# 			continue

# 		# 3. Line Removed (Soft-Removed via custom_is_removed)
# 		if not old_row.get("custom_is_removed") and row.get("custom_is_removed"):
# 			old_data = _get_item_snapshot(old_row)
# 			old_data["custom_is_removed"] = 0
# 			new_data = _get_item_snapshot(row)
# 			new_data["custom_is_removed"] = 1

# 			log_billing_event(
# 				reference_doctype="Sales Invoice",
# 				reference_name=doc.name,
# 				event_type="Line Removed",
# 				old_value=old_data,
# 				new_value=new_data,
# 				remarks=row.get("custom_comment"),
# 			)
# 			continue

# 		# 4. Rate Overridden
# 		old_final = flt(old_row.get("custom_final_rate"))
# 		new_final = flt(row.get("custom_final_rate"))
# 		rate_changed = flt(old_row.rate) != flt(row.rate) or old_final != new_final

# 		if rate_changed:
# 			log_billing_event(
# 				reference_doctype="Sales Invoice",
# 				reference_name=doc.name,
# 				event_type="Rate Overridden",
# 				old_value={
# 					"item": item_label,
# 					"custom_vehicle": row.get("custom_vehicle"),
# 					"rate": old_row.rate,
# 					"custom_final_rate": old_final,
# 					"margin_rate_or_amount": old_row.margin_rate_or_amount,
# 				},
# 				new_value={
# 					"item": item_label,
# 					"custom_vehicle": row.get("custom_vehicle"),
# 					"rate": row.rate,
# 					"custom_final_rate": new_final,
# 					"margin_rate_or_amount": row.margin_rate_or_amount,
# 				},
# 				remarks=row.get("custom_rate_override_reason") or row.get("custom_comment"),
# 			)

# 		# 5. Pricing Changed
# 		if (
# 			flt(old_row.get("custom_original_rate")) != flt(row.get("custom_original_rate"))
# 			or flt(old_row.price_list_rate) != flt(row.price_list_rate)
# 			or old_row.get("custom_rate_code") != row.get("custom_rate_code")
# 		):
# 			log_billing_event(
# 				reference_doctype="Sales Invoice",
# 				reference_name=doc.name,
# 				event_type="Pricing Changed",
# 				old_value={
# 					"item": item_label,
# 					"custom_rate_code": old_row.get("custom_rate_code"),
# 					"custom_original_rate": old_row.get("custom_original_rate"),
# 					"price_list_rate": old_row.price_list_rate,
# 				},
# 				new_value={
# 					"item": item_label,
# 					"custom_rate_code": row.get("custom_rate_code"),
# 					"custom_original_rate": row.get("custom_original_rate"),
# 					"price_list_rate": row.price_list_rate,
# 				},
# 				remarks=row.get("custom_comment"),
# 			)

# 		# 6. Item-level Discount Modified
# 		old_disc_pct = max(flt(old_row.discount_percentage), 0)
# 		new_disc_pct = max(flt(row.discount_percentage), 0)
# 		old_disc_amt = max(flt(old_row.discount_amount), 0)
# 		new_disc_amt = max(flt(row.discount_amount), 0)

# 		if not rate_changed and (old_disc_pct != new_disc_pct or old_disc_amt != new_disc_amt):
# 			log_billing_event(
# 				reference_doctype="Sales Invoice",
# 				reference_name=doc.name,
# 				event_type="Discount Modified",
# 				old_value={
# 					"item": item_label,
# 					"custom_vehicle": row.get("custom_vehicle"),
# 					"discount_percentage": old_disc_pct,
# 					"discount_amount": old_disc_amt,
# 				},
# 				new_value={
# 					"item": item_label,
# 					"custom_vehicle": row.get("custom_vehicle"),
# 					"discount_percentage": new_disc_pct,
# 					"discount_amount": new_disc_amt,
# 				},
# 			)

# 		# 7. Warranty Status Changed (custom_billing_decision)
# 		if old_row.get("custom_billing_decision") != row.get("custom_billing_decision"):
# 			log_billing_event(
# 				reference_doctype="Sales Invoice",
# 				reference_name=doc.name,
# 				event_type="Warranty Status Changed",
# 				old_value={
# 					"item": item_label,
# 					"custom_vehicle": row.get("custom_vehicle"),
# 					"custom_billing_decision": old_row.get("custom_billing_decision"),
# 				},
# 				new_value={
# 					"item": item_label,
# 					"custom_vehicle": row.get("custom_vehicle"),
# 					"custom_billing_decision": row.get("custom_billing_decision"),
# 				},
# 				remarks=row.get("custom_comment"),
# 			)

# 	# 8. Line Removed (Hard-Deleted Row)
# 	for name, old_row in old_items.items():
# 		if name not in new_items:
# 			log_billing_event(
# 				reference_doctype="Sales Invoice",
# 				reference_name=doc.name,
# 				event_type="Line Removed",
# 				old_value=_get_item_snapshot(old_row),
# 				remarks=old_row.get("custom_comment"),
# 			)


import json
import frappe
from frappe.model.document import Document
from frappe.utils import flt, now_datetime


WHITE_COMPANY = "Track and Trace Zambia Limited"
BLACK_COMPANY = "Track and Trace Zambia LTD (Black)"


class BillingAuditLog(Document):
	pass


def log_billing_event(
	reference_doctype,
	reference_name,
	event_type,
	old_value=None,
	new_value=None,
	remarks=None,
	performed_by=None,
):
	if isinstance(old_value, (dict, list)):
		old_value = json.dumps(old_value, default=str, indent=2)
	if isinstance(new_value, (dict, list)):
		new_value = json.dumps(new_value, default=str, indent=2)

	doc = frappe.get_doc(
		{
			"doctype": "Billing Audit Log",
			"reference_doctype": reference_doctype,
			"reference_name": reference_name,
			"event_type": event_type,
			"old_value": old_value,
			"new_value": new_value,
			"performed_by": performed_by or frappe.session.user,
			"performed_on": now_datetime(),
			"remarks": remarks,
		}
	)
	doc.insert(ignore_permissions=True)


def on_sales_invoice_after_insert(doc, method=None):
	log_billing_event(
		reference_doctype="Sales Invoice",
		reference_name=doc.name,
		event_type="Sales Invoice Created",
		new_value={"customer": doc.customer, "grand_total": doc.grand_total},
	)


def on_sales_invoice_submit(doc, method=None):
	log_billing_event(
		reference_doctype="Sales Invoice",
		reference_name=doc.name,
		event_type="Sales Invoice Submitted",
		old_value="Draft",
		new_value="Submitted",
	)


def on_payment_entry_submit(doc, method=None):
	for ref in doc.get("references") or []:
		if ref.reference_doctype == "Sales Invoice" and ref.reference_name and flt(ref.allocated_amount) > 0:
			log_billing_event(
				reference_doctype="Sales Invoice",
				reference_name=ref.reference_name,
				event_type="Payment Mapped",
				new_value={
					"payment_entry": doc.name,
					"payment_type": doc.payment_type,
					"mode_of_payment": doc.mode_of_payment,
					"paid_amount": doc.paid_amount,
					"allocated_amount": ref.allocated_amount,
					"outstanding_amount": ref.outstanding_amount,
					"posting_date": str(doc.posting_date),
				},
				remarks=doc.remarks or f"Payment {doc.name} mapped to {ref.reference_name}",
			)


def on_sales_invoice_update(doc, method=None):
	if doc.is_new():
		return

	before = doc.get_doc_before_save()
	if not before:
		return

	_track_invoice_level_changes(doc, before)
	_track_item_level_changes(doc, before)


def on_customer_update(doc, method=None):
	if doc.is_new():
		return

	before = doc.get_doc_before_save()
	if not before:
		return

	old_company = before.get("custom_billing_company")
	new_company = doc.get("custom_billing_company")

	if old_company != new_company and new_company == WHITE_COMPANY:
		log_billing_event(
			reference_doctype="Customer",
			reference_name=doc.name,
			event_type="Customer Converted",
			old_value={"custom_billing_company": old_company},
			new_value={"custom_billing_company": new_company},
			remarks=f"Customer billing company converted from {old_company or 'Black'} to {new_company}",
		)


def _is_system_additional_charge(row):
	return bool(row.get("custom_is_additional_charge")) or row.item_code == "Additional Service Charge"


def _get_item_snapshot(row):
	return {
		"item_code": row.item_code,
		"item_name": row.item_name,
		"barcode": row.get("barcode"),
		"custom_vehicle": row.get("custom_vehicle"),
		"custom_vehicle_type": row.get("custom_vehicle_type"),
		"custom_billing_month_label": row.get("custom_billing_month_label"),
		"custom_billing_decision": row.get("custom_billing_decision"),
		"custom_is_subscription": row.get("custom_is_subscription"),
		"custom_is_installation": row.get("custom_is_installation"),
		"custom_is_component": row.get("custom_is_component"),
		"custom_included": row.get("custom_included"),
		"qty": row.qty,
		"rate": row.rate,
		"amount": row.amount,
		"base_net_amount": row.base_net_amount,
		"income_account": row.get("income_account"),
	}


def _track_invoice_level_changes(doc, before):
	# 1. Sales Invoice Approved
	old_status = before.get("custom_billing_review_status")
	new_status = doc.get("custom_billing_review_status")
	if old_status != new_status and new_status == "Approved":
		log_billing_event(
			reference_doctype="Sales Invoice",
			reference_name=doc.name,
			event_type="Sales Invoice Approved",
			old_value=old_status,
			new_value=new_status,
		)

	# 2. Invoice-level Discount Modified
	if flt(doc.discount_amount) != flt(before.discount_amount) or flt(
		doc.additional_discount_percentage
	) != flt(before.additional_discount_percentage):
		log_billing_event(
			reference_doctype="Sales Invoice",
			reference_name=doc.name,
			event_type="Discount Modified",
			old_value={
				"discount_percentage": before.additional_discount_percentage,
				"discount_amount": before.discount_amount,
			},
			new_value={
				"discount_percentage": doc.additional_discount_percentage,
				"discount_amount": doc.discount_amount,
			},
		)

	# 3. Advance Applied (with advance payment entry references)
	if flt(doc.total_advance) != flt(before.total_advance) and flt(doc.total_advance) > 0:
		applied_advances = [
			{
				"reference_type": adv.reference_type,
				"reference_name": adv.reference_name,
				"allocated_amount": adv.allocated_amount,
			}
			for adv in (doc.get("advances") or [])
			if flt(adv.allocated_amount) > 0
		]
		log_billing_event(
			reference_doctype="Sales Invoice",
			reference_name=doc.name,
			event_type="Advance Applied",
			old_value={"total_advance": before.total_advance},
			new_value={
				"total_advance": doc.total_advance,
				"advances": applied_advances,
			},
		)


def _track_item_level_changes(doc, before):
	old_items = {
		row.name: row for row in (before.items or []) if not _is_system_additional_charge(row)
	}
	new_items = {
		row.name: row for row in (doc.items or []) if not _is_system_additional_charge(row)
	}

	for name, row in new_items.items():
		# 1. Line Added
		if name not in old_items:
			log_billing_event(
				reference_doctype="Sales Invoice",
				reference_name=doc.name,
				event_type="Line Added",
				new_value=_get_item_snapshot(row),
				remarks=row.get("custom_comment"),
			)
			continue

		old_row = old_items[name]
		item_label = f"{row.item_code} ({row.get('custom_vehicle') or row.idx})"

		# 2. Component Waived / Subscription Waived / Subscription Re-enabled
		old_waived = bool(old_row.get("custom_waived")) or old_row.get("custom_billing_decision") == "Waived"
		new_waived = bool(row.get("custom_waived")) or row.get("custom_billing_decision") == "Waived"

		if old_waived != new_waived:
			if new_waived:
				event = "Component Waived" if row.get("custom_is_component") else "Subscription Waived"
			else:
				event = "Subscription Re-enabled"

			log_billing_event(
				reference_doctype="Sales Invoice",
				reference_name=doc.name,
				event_type=event,
				old_value={
					"item": item_label,
					"custom_vehicle": row.get("custom_vehicle"),
					"custom_billing_decision": old_row.get("custom_billing_decision"),
					"custom_waived": old_row.get("custom_waived"),
					"rate": old_row.rate,
				},
				new_value={
					"item": item_label,
					"custom_vehicle": row.get("custom_vehicle"),
					"custom_billing_decision": row.get("custom_billing_decision"),
					"custom_waived": row.get("custom_waived"),
					"rate": row.rate,
				},
				remarks=row.get("custom_waiver_reason") or row.get("custom_comment"),
			)
			continue

		# 3. Line Removed (Soft-Removed via custom_is_removed)
		if not old_row.get("custom_is_removed") and row.get("custom_is_removed"):
			old_data = _get_item_snapshot(old_row)
			old_data["custom_is_removed"] = 0
			new_data = _get_item_snapshot(row)
			new_data["custom_is_removed"] = 1

			log_billing_event(
				reference_doctype="Sales Invoice",
				reference_name=doc.name,
				event_type="Line Removed",
				old_value=old_data,
				new_value=new_data,
				remarks=row.get("custom_comment"),
			)
			continue

		# 4. Rate Overridden
		old_final = flt(old_row.get("custom_final_rate"))
		new_final = flt(row.get("custom_final_rate"))
		rate_changed = flt(old_row.rate) != flt(row.rate) or old_final != new_final

		if rate_changed:
			log_billing_event(
				reference_doctype="Sales Invoice",
				reference_name=doc.name,
				event_type="Rate Overridden",
				old_value={
					"item": item_label,
					"custom_vehicle": row.get("custom_vehicle"),
					"rate": old_row.rate,
					"custom_final_rate": old_final,
					"margin_rate_or_amount": old_row.margin_rate_or_amount,
				},
				new_value={
					"item": item_label,
					"custom_vehicle": row.get("custom_vehicle"),
					"rate": row.rate,
					"custom_final_rate": new_final,
					"margin_rate_or_amount": row.margin_rate_or_amount,
				},
				remarks=row.get("custom_rate_override_reason") or row.get("custom_comment"),
			)

		# 5. Pricing Changed
		if (
			flt(old_row.get("custom_original_rate")) != flt(row.get("custom_original_rate"))
			or flt(old_row.price_list_rate) != flt(row.price_list_rate)
			or old_row.get("custom_rate_code") != row.get("custom_rate_code")
		):
			log_billing_event(
				reference_doctype="Sales Invoice",
				reference_name=doc.name,
				event_type="Pricing Changed",
				old_value={
					"item": item_label,
					"custom_rate_code": old_row.get("custom_rate_code"),
					"custom_original_rate": old_row.get("custom_original_rate"),
					"price_list_rate": old_row.price_list_rate,
				},
				new_value={
					"item": item_label,
					"custom_rate_code": row.get("custom_rate_code"),
					"custom_original_rate": row.get("custom_original_rate"),
					"price_list_rate": row.price_list_rate,
				},
				remarks=row.get("custom_comment"),
			)

		# 6. Item-level Discount Modified
		old_disc_pct = max(flt(old_row.discount_percentage), 0)
		new_disc_pct = max(flt(row.discount_percentage), 0)
		old_disc_amt = max(flt(old_row.discount_amount), 0)
		new_disc_amt = max(flt(row.discount_amount), 0)

		if not rate_changed and (old_disc_pct != new_disc_pct or old_disc_amt != new_disc_amt):
			log_billing_event(
				reference_doctype="Sales Invoice",
				reference_name=doc.name,
				event_type="Discount Modified",
				old_value={
					"item": item_label,
					"custom_vehicle": row.get("custom_vehicle"),
					"discount_percentage": old_disc_pct,
					"discount_amount": old_disc_amt,
				},
				new_value={
					"item": item_label,
					"custom_vehicle": row.get("custom_vehicle"),
					"discount_percentage": new_disc_pct,
					"discount_amount": new_disc_amt,
				},
			)

		# 7. Warranty Status Changed (custom_billing_decision)
		if old_row.get("custom_billing_decision") != row.get("custom_billing_decision"):
			log_billing_event(
				reference_doctype="Sales Invoice",
				reference_name=doc.name,
				event_type="Warranty Status Changed",
				old_value={
					"item": item_label,
					"custom_vehicle": row.get("custom_vehicle"),
					"custom_billing_decision": old_row.get("custom_billing_decision"),
				},
				new_value={
					"item": item_label,
					"custom_vehicle": row.get("custom_vehicle"),
					"custom_billing_decision": row.get("custom_billing_decision"),
				},
				remarks=row.get("custom_comment"),
			)

	# 8. Line Removed (Hard-Deleted Row)
	for name, old_row in old_items.items():
		if name not in new_items:
			log_billing_event(
				reference_doctype="Sales Invoice",
				reference_name=doc.name,
				event_type="Line Removed",
				old_value=_get_item_snapshot(old_row),
				remarks=old_row.get("custom_comment"),
			)
