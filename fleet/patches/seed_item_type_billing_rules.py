import frappe


def execute():
    settings = frappe.get_doc("Fleet Billing Settings")
    existing = {row.item_type for row in settings.get("item_type_billing_rules", [])}
    types = set(frappe.get_all("Item Type", pluck="name"))
    types.update(frappe.get_all("Item", filters={"custom_item_type": ["is", "set"]}, pluck="custom_item_type"))
    types.update(("GPS Device", "Dashcam"))
    for item_type in sorted(types - existing):
        canonical_type = frappe.db.exists("Item Group", item_type)
        if canonical_type in existing:
            continue
        if not canonical_type:
            frappe.get_doc({"doctype": "Item Group", "item_group_name": item_type,
                            "parent_item_group": "All Item Groups", "is_group": 0}).insert(ignore_permissions=True)
        item_type = canonical_type or item_type
        settings.append("item_type_billing_rules", {
            "item_type": item_type,
            "installation_charge": 1,
            "subscription_charge": int(item_type.casefold() in ("gps device", "dashcam")),
        })
        existing.add(item_type)
    settings.save(ignore_permissions=True)
    frappe.clear_document_cache("Fleet Billing Settings", "Fleet Billing Settings")
