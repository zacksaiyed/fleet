from fleet.custom_py.warehouse_company import global_stock_company
import re
import frappe
from frappe import _
from frappe.model.naming import getseries
from frappe.utils import flt, now_datetime, today,getdate

WHITE_COMPANY = "Track and Trace Zambia Limited"
BLACK_COMPANY = "Track and Trace Zambia LTD (Black)"


def sync_billing_classification(doc):
    aliases = {"White": WHITE_COMPANY, "Black": BLACK_COMPANY}
    classification = aliases.get(doc.custom_customer_classification, doc.custom_customer_classification)
    company = doc.custom_billing_company
    if not doc.is_new() and doc.has_value_changed("custom_billing_company") and not doc.has_value_changed("custom_customer_classification"):
        classification = company
    if classification:
        doc.custom_customer_classification = classification
        doc.custom_billing_company = classification
    elif company:
        doc.custom_customer_classification = company


def validate_customer(doc, method=None):

    check_cutoff_days(doc)
    sync_billing_classification(doc)

    if not doc.is_new() and doc.has_value_changed("custom_customer_classification"):
        old_doc = doc.get_doc_before_save()
        old_val = old_doc.custom_customer_classification if old_doc else ""

        if old_val and old_val != doc.custom_customer_classification:
            if not doc.custom_conversion_effective_date:
                frappe.throw(_("Conversion Effective Date is required when Customer Classification changes."))
            if not (doc.custom_conversion_reason or "").strip():
                frappe.throw(_("Conversion Reason is required when Customer Classification changes."))
            doc.custom_previous_classification = old_val
            doc.custom_conversion_approved_by = frappe.session.user
            doc.custom_conversion_approved_on = now_datetime()

    
    if doc.is_new():
        set_default_fleet_billing_settings(doc)
        
    set_component_default_prices(doc)
    set_component_price_currencies(doc)
    validate_component_price_periods(doc)
    prepare_price_history_logs(doc)

    # NAYA CODE: Track Invoice Frequency Changes Before Save
    track_invoice_frequency_change(doc)


@frappe.whitelist(methods=["POST"])
def convert_component_price(customer: str, company: str, source: str, target: str, amount: float) -> float:
    if customer and not customer.startswith("new-"):
        frappe.get_doc("Customer", customer).check_permission("write")
    else:
        frappe.has_permission("Customer", "create", throw=True)
    local_currency = frappe.get_cached_value("Company", company, "default_currency") if company else None
    if not local_currency or source not in ("USD", local_currency) or target not in ("USD", local_currency):
        frappe.throw(_("Component prices support USD and the billing company's currency."))
    if source == target:
        return flt(amount)
    rate = flt(frappe.db.get_single_value("Fleet Billing Settings", "usd_to_local"))
    if rate <= 0:
        frappe.throw(_("Set a valid USD to local exchange rate in Fleet Billing Settings."))
    return flt(amount) * rate if source == "USD" else flt(amount) / rate


def set_component_price_currencies(doc):
    for row in doc.get("custom_customer_component_price", []):
        if row.is_new() and not row.get("price_currency"):
            row.price_currency = row.get("default_price_currency") or "ZMW"


def set_component_default_prices(doc):
    from fleet.billing.component_prices import update_customer_defaults

    update_customer_defaults(doc)


@frappe.whitelist(methods=["GET"])
def get_component_selling_price(customer: str, item_group: str, company: str = "", date: str = ""):
    from fleet.billing.component_prices import get_group_price

    if customer and not customer.startswith("new-"):
        doc = frappe.get_doc("Customer", customer)
        doc.check_permission("write")
    else:
        frappe.has_permission("Customer", "create", throw=True)
        doc = frappe.new_doc("Customer")
        if company:
            frappe.get_doc("Company", company).check_permission("read")
        doc.custom_billing_company = company
    frappe.get_doc("Item Group", item_group).check_permission("read")
    return get_group_price(doc, item_group, date or today()) or {}


def validate_component_price_periods(doc):
    rows = doc.get("custom_customer_component_price", [])
    for index, row in enumerate(rows):
        if not row.item_group:
            frappe.throw(_("Select an Item Group for every customer component price."))
        start = getdate(row.effective_from) if row.effective_from else None
        end = getdate(row.effective_to) if row.effective_to else None
        if start and end and end < start:
            frappe.throw(_("Component price Effective To cannot be before Effective From."))
        for previous in rows[:index]:
            if previous.item_group != row.item_group:
                continue
            if (previous.effective_to and start and getdate(previous.effective_to) < start) or (
                end and previous.effective_from and end < getdate(previous.effective_from)
            ):
                continue
            if flt(previous.customer_price) != flt(row.customer_price) or previous.price_currency != row.price_currency:
                frappe.throw(_("Conflicting component prices for Item Group {0}. Use non-overlapping effective dates.").format(row.item_group))


def on_update(doc, method=None):

    create_customer_warehouse(doc.name)
    
    save_pending_history_logs(doc)

# ==============================================================
# UPDATED FUNCTION: Customer Doctype ke liye (Jyada se Kam frequency check ke sath)
# ==============================================================
def track_invoice_frequency_change(doc):
    """Agar Invoice Frequency change hoti hai toh purani value track karein aur sirf tabhi bill banayein jab frequency kam hui ho"""
    from frappe.utils import getdate, today, add_days, add_months

    if not doc.is_new() and doc.get_doc_before_save():
        old_doc = doc.get_doc_before_save()

        # String se integer me convert kar rahe hain taaki < ya > ka comparison ho sake
        old_freq = int(old_doc.get("custom_invoice_frequency_months") or 1)
        new_freq = int(doc.get("custom_invoice_frequency_months") or 1)

        if old_freq != new_freq:

            # 1. Track Previous Frequency (Yeh hamesha hoga)
            doc.custom_previous_invoice_frequency_months = old_freq
            doc.custom_previous_invoice_frequency_months_ = old_freq
            doc.custom_invoice_frequency_changed_on = today()

            # 2. CONDITION: Agar Nayi Frequency Purani se KAM hai (e.g., 12 se 3) tabhi turant bill banega
            if new_freq < old_freq:
                current_date = getdate(today())
                # current_date = getdate("2026-06-01")

                first_day_current_month = getdate(f"{current_date.year}-{current_date.month:02d}-01")
                cycle_end_date = add_days(first_day_current_month, -1)

                last_billed = doc.custom_last_billed_upto_date

                if last_billed:
                    cycle_start_date = add_days(getdate(last_billed), 1)
                else:
                    # Agar installation ke baad pehla bill hai toh default start date laayein
                    from fleet.custom_py.billing import get_default_billing_start_date
                    default_start = get_default_billing_start_date(doc.name)

                    if default_start:
                        cycle_start_date = getdate(default_start)
                    else:
                        cycle_start_date = add_months(first_day_current_month, -old_freq)

                # Agar pending din hain toh bill generate karo
                if cycle_start_date <= cycle_end_date:
                    try:
                        from fleet.custom_py.billing import generate_customer_invoice

                        generate_customer_invoice(
                            customer_id=doc.name,
                            from_date=cycle_start_date,
                            to_date=cycle_end_date
                        )

                        # Bill banne ke baad naya last_billed_date set karein
                        doc.custom_last_billed_upto_date = cycle_end_date

                    except Exception as e:
                        frappe.log_error(f"Mid-cycle billing failed for {doc.name} on frequency change: {str(e)}", "Frequency Change Billing Error")


def create_customer_warehouse(customer_name):
    """Sahi fieldname (custom_customer_name) ke saath Warehouse check aur create karna"""
    existing = frappe.db.get_value("Warehouse", {"custom_customer_name": customer_name, "company": global_stock_company()}, "name")
    
    if not existing:
        wh = frappe.get_doc({
            "doctype": "Warehouse",
            "warehouse_name": f"{customer_name} - S",
            "company": global_stock_company(),
            "custom_customer_name": customer_name,
            "warehouse_type": "Transit",
        })
        wh.flags.ignore_links = True  
        wh.insert(ignore_permissions=True)


def prepare_price_history_logs(doc):
    """Save hone se pehle purane aur naye rates compare karke pending logs list banana"""
    doc.flags.pending_price_logs = []
    
    if doc.is_new() or not doc.get_doc_before_save():
        for row in doc.get("custom_customer_component_price") or []:
            if row.get("item_group"):
                doc.flags.pending_price_logs.append({
                    "item_group": row.item_group,
                    "customer_price": flt(row.customer_price),
                    "price_currency": row.get("price_currency"),
                    "use_selling_price": row.get("use_selling_price"),
                    "effective_from": row.effective_from,
                    "effective_to": row.effective_to
                })
        return

    old_doc = doc.get_doc_before_save()
    old_prices = {}

    for old_row in old_doc.get("custom_customer_component_price") or []:
        if old_row.get("item_group"):
            old_prices[old_row.name] = {
                "item_group": old_row.item_group,
                "price": flt(old_row.customer_price),
                "currency": old_row.get("price_currency"),
                "use_selling_price": old_row.get("use_selling_price"),
                "from": str(old_row.effective_from or ""),
                "to": str(old_row.effective_to or "")
            }

    for current_row in doc.get("custom_customer_component_price") or []:
        if not current_row.get("item_group"):
            continue
            
        group_name = str(current_row.item_group)
        old_data = old_prices.get(current_row.name)
        
        c_price = flt(current_row.customer_price)
        c_from = str(current_row.effective_from or "")
        c_to = str(current_row.effective_to or "")

        needs_log = False
        if not old_data:
            needs_log = True 
        elif group_name != old_data["item_group"]:
            needs_log = True
        elif current_row.get("use_selling_price") != old_data["use_selling_price"]:
            needs_log = True
        elif c_price != old_data["price"]:
            needs_log = True 
        elif current_row.get("price_currency") != old_data["currency"]:
            needs_log = True
        elif c_from != old_data["from"] or c_to != old_data["to"]:
            needs_log = True 

        if needs_log:
            doc.flags.pending_price_logs.append({
                "item_group": group_name,
                "customer_price": current_row.customer_price,
                "use_selling_price": current_row.get("use_selling_price"),
                "price_currency": current_row.get("price_currency"),
                "effective_from": current_row.effective_from,
                "effective_to": current_row.effective_to
            })


def save_pending_history_logs(doc):

    if doc.flags.get("pending_price_logs"):
        for log in doc.flags.pending_price_logs:
            create_history_log(
                customer=doc.name,
                item_group=log["item_group"],
                customer_price=log["customer_price"],
                price_currency=log.get("price_currency"),
                use_selling_price=log.get("use_selling_price"),
                effective_from=log["effective_from"],
                effective_to=log["effective_to"]
            )
        doc.flags.pending_price_logs = []


def create_history_log(customer, item_group, customer_price, effective_from, effective_to, price_currency=None, use_selling_price=0):

    history_doc = frappe.get_doc({
        "doctype": "Customer Component Price History",
        "customer": customer,
        "item_group": str(item_group).strip(),
        "rate": customer_price,
        "use_selling_price": use_selling_price,
        "price_currency": price_currency,
        "effective_from": effective_from,
        "effective_to": effective_to,
        "changed_by": frappe.session.user,
        "changed_on": now_datetime(),
        "custom_changed_": now_datetime()
    })
    history_doc.flags.ignore_links = True  
    history_doc.insert(ignore_permissions=True)


def set_default_fleet_billing_settings(doc):
    """Fleet Billing Settings se values auto-fetch karna"""
    if frappe.db.exists("DocType", "Fleet Billing Settings"):
        settings = frappe.get_cached_doc("Fleet Billing Settings")
        if not doc.get("custom_usd_0"): doc.custom_usd_0 = flt(settings.get("usd0") or 0)
        if not doc.get("custom_usd_1"): doc.custom_usd_1 = flt(settings.get("usd1") or 0)
        if not doc.get("custom_local0"): doc.custom_local0 = flt(settings.get("local0") or 0)
        if not doc.get("custom_local1"): doc.custom_local1 = flt(settings.get("local1") or 0)


def check_cutoff_days(doc):
    """Days validation logic"""
    if doc.get("custom_installation_cutoff_day") and (int(doc.custom_installation_cutoff_day) < 1 or int(doc.custom_installation_cutoff_day) > 31):
        frappe.throw(_("Installation Cutoff Day must be between 1 and 31."))
    if doc.get("custom_active_satus_cutoff_day") and (int(doc.custom_active_satus_cutoff_day) < 1 or int(doc.custom_active_satus_cutoff_day) > 31):
        frappe.throw(_("Active Status Cutoff Day must be between 1 and 31."))
    if doc.get("custom_suspension_threshold_percent") and (float(doc.custom_suspension_threshold_percent) < 1 or float(doc.custom_suspension_threshold_percent) > 100):
        frappe.throw(_("Suspension Threshold Percent must be between 0 and 100."))


@frappe.whitelist()
def get_default_billing_settings():
    if frappe.db.exists("DocType", "Fleet Billing Settings"):
        settings = frappe.get_cached_doc("Fleet Billing Settings")
        return {"usd0": flt(settings.get("usd0")), "usd1": flt(settings.get("usd1")), "local0": flt(settings.get("local0")), "local1": flt(settings.get("local1"))}
    return {"usd0": 0, "usd1": 0, "local0": 0, "local1": 0}


def sync_vehicle_component_prices(doc, method=None):
    if not doc.custom_customer:
        return
    installed = {
        row.item.rstrip(" "): row for row in doc.get("custom_vehicle_item", [])
        if row.item and row.status == "Installed" and not row.get("serial_no")
    }
    if not installed:
        return
    items = frappe.get_all(
        "Item", filters={"name": ["in", list(installed)]},
        fields=["name", "item_group"],
    )
    frappe.db.sql("SELECT name FROM `tabCustomer` WHERE name = %s FOR UPDATE", (doc.custom_customer,))
    customer = frappe.get_doc("Customer", doc.custom_customer)
    existing = {row.item_group for row in customer.get("custom_customer_component_price", [])}
    changed = False
    for item in items:
        item_group = item.item_group
        if not item_group or item_group in existing:
            continue
        installation = installed[item.name.rstrip(" ")]
        from fleet.billing.component_prices import get_selling_price
        effective_from = installation.get("date_of_installation") or installation.date or today()
        price = get_selling_price(customer, item.name, effective_from)
        if not price:
            continue
        customer.append("custom_customer_component_price", {
            "item_group": item_group,
            "default_price": price.rate,
            "customer_price": price.rate,
            "price_currency": price.currency,
            "effective_from": effective_from,
            "use_selling_price": 1,
            "last_vehicle": doc.name,
        })
        existing.add(item_group)
        changed = True
    if changed:
        customer.save(ignore_permissions=True)


def autoname_customer(doc, method=None):
    while True:
        serial_no = getseries("TTZ-CUSTOMER-", 5)
        name = get_customer_series_name(doc, serial_no)
        if not frappe.db.exists("Customer", name):
            doc.name = name
            return


def get_customer_series_name(doc, serial_no):
    if not doc.get("custom_is_group") and doc.get("custom_parent_customer"):
        parent_name = frappe.db.get_value("Customer", doc.custom_parent_customer, "customer_name")
        if parent_name:
            parent_name = re.sub(r"[^A-Za-z0-9]", "", parent_name)
            return f"TTZ-{parent_name}-{serial_no}"
    return f"TTZ-{serial_no}"


def update_customer_id_on_change(doc, method=None):
    if doc.flags.in_insert or doc.flags.in_rename:
        return
    if not doc.name or not doc.name.startswith("TTZ-"):
        return

    parts = doc.name.split("-")
    serial_no = parts[-1]
    if not re.fullmatch(r"\d{5}", serial_no):
        return

    expected_name = get_customer_series_name(doc, serial_no)
    if doc.name != expected_name and not frappe.db.exists("Customer", expected_name):
        original_customer_name = doc.customer_name
        frappe.rename_doc("Customer", doc.name, expected_name, force=True, show_alert=False)
        frappe.db.set_value("Customer", expected_name, "customer_name", original_customer_name, update_modified=False)
