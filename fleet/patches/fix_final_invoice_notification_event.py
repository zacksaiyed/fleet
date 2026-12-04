import frappe


def execute():
	name = "Fleet Final Invoice PDF"
	if frappe.db.exists("Notification", name):
		notification = frappe.get_doc("Notification", name)
		notification.event = "Submit"
		notification.value_changed = None
		notification.save(ignore_permissions=True)
