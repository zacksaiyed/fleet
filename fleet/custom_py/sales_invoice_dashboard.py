from frappe import _


def get_dashboard_data(data):
    data.setdefault("non_standard_fieldnames", {})["Billing Audit Log"] = "reference_name"
    data.setdefault("dynamic_links", {})["reference_name"] = [
        "Sales Invoice", "reference_doctype"
    ]
    data.setdefault("transactions", []).append(
        {"label": _("Billing Audit"), "items": ["Billing Audit Log"]}
    )
    return data
