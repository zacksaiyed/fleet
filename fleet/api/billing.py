import re
import json
import calendar
from datetime import datetime
import pytz
import frappe
from frappe.model.naming import make_autoname
from frappe.utils import getdate, add_months, add_days, get_last_day, today

def _clean_slug(text, max_len=25):
	if not text:
		return "UNKNOWN"
	cleaned = re.sub(r"[^A-Za-z0-9]+", "-", str(text)).strip("-").upper()
	return cleaned[:max_len] or "UNKNOWN"


def _get_lusaka_now():
	tz_name = frappe.db.get_single_value("System Settings", "time_zone") or "Africa/Lusaka"
	tz = pytz.timezone(tz_name)
	return datetime.now(tz).replace(tzinfo=None)


def autoname_sales_invoice(doc, method=None):
	now = _get_lusaka_now()
	date_str = now.strftime("%Y-%m-%d")

	parent_slug = None
	if doc.customer:
		parent_customer = frappe.db.get_value(
			"Customer", doc.customer, "custom_parent_customer"
		)
		if parent_customer:
			parent_raw = frappe.db.get_value(
				"Customer", parent_customer, "customer_name"
			)
			parent_slug = _clean_slug(parent_raw)

	series_key = f"ACC-SLIN-{date_str}-"
	seq_name = make_autoname(f"{series_key}.#####")
	seq_num = seq_name.replace(series_key, "")

	if parent_slug:
		doc.name = f"ACC-SLIN-{parent_slug}-{date_str}-{seq_num}"
	else:
		doc.name = f"ACC-SLIN-{date_str}-{seq_num}"




# def _clean_slug(text, max_len=25):
# 	if not text:
# 		return "UNKNOWN"
# 	cleaned = re.sub(r"[^A-Za-z0-9]+", "-", str(text)).strip("-").upper()
# 	return cleaned[:max_len] or "UNKNOWN"


# def _get_lusaka_now():
# 	tz_name = frappe.db.get_single_value("System Settings", "time_zone") or "Africa/Lusaka"
# 	tz = pytz.timezone(tz_name)
# 	return datetime.now(tz).replace(tzinfo=None)


# def autoname_sales_invoice(doc, method=None):
# 	now = _get_lusaka_now()
# 	date_str = now.strftime("%Y-%m-%d")

# 	if doc.customer:
# 		cust_info = frappe.db.get_value(
# 			"Customer",
# 			doc.customer,
# 			["customer_name", "custom_parent_customer"],
# 			as_dict=True,
# 		)
# 		if cust_info:
# 			cust_name = _clean_slug(cust_info.customer_name)
# 			if cust_info.custom_parent_customer:
# 				parent_raw = frappe.db.get_value(
# 					"Customer", cust_info.custom_parent_customer, "customer_name"
# 				)
# 				parent_name = _clean_slug(parent_raw)
# 				prefix = f"ACC-SLIN-{cust_name}-{parent_name}-{date_str}-"
# 			else:
# 				prefix = f"ACC-SLIN-{cust_name}-{date_str}-"
# 		else:
# 			prefix = f"ACC-SLIN-SYSTEM-{date_str}-"
# 	else:
# 		prefix = f"ACC-SLIN-SYSTEM-{date_str}-"

# 	doc.name = make_autoname(f"{prefix}.#####")

@frappe.whitelist()
def get_billing_data(docname=None):
    if not docname:
        return []
        
    json_data = frappe.db.get_value("Sales Invoice", docname, "custom_fleet_data_json")
    
    if json_data:
        return json.loads(json_data)
        
    return []

@frappe.whitelist()
def get_all_vehicles():
    return frappe.get_all("Vehicle", fields=["license_plate"])

@frappe.whitelist()

def get_vehicle_classification(vehicle_name, date):
    t_date = getdate(date)
    month_start = getdate(f"{t_date.year}-{t_date.month:02d}-01")

    # 1. Check if Vehicle Classification Log exists for this vehicle and month
    log_val = frappe.db.get_value(
        "Vehicle Classification Log",
        filters={"vehicle": vehicle_name, "month": month_start},
        fieldname="classification_type"
    )
    if log_val:
        return "CB" if (log_val or "").upper() == "CB" else "LOCAL"

    # 2. Fallback to computing dynamically
    from fleet.api.classification_scheduler import compute_vehicle_monthly_classification
    return compute_vehicle_monthly_classification(vehicle_name, date)


@frappe.whitelist()
def get_customer_billing_currency(customer):
    billing_currency = customer.custom_billing_currency
    if not billing_currency and customer.custom_parent_customer:
        billing_currency = frappe.db.get_value("Customer", customer.custom_parent_customer, "custom_billing_currency")
    return billing_currency or "USD"

@frappe.whitelist()
def get_subscription_rate(customer, vehicle_classification, billing_currency, target_date):
    # Map rates according to specification:
    if billing_currency == "USD":
        if vehicle_classification == "CB":
            field_history = "usd_0"
            field_customer = "custom_usd_0"
            field_settings = "usd0"
        else:
            field_history = "usd_1"
            field_customer = "custom_usd_1"
            field_settings = "usd1"
    elif billing_currency == "LOCAL":
        if vehicle_classification == "CB":
            field_history = "local_0"
            field_customer = "custom_local0"
            field_settings = "local0"
        else:
            field_history = "local_1"
            field_customer = "custom_local1"
            field_settings = "local1"
    else: # BOTH mode
        if vehicle_classification == "CB":
            field_history = "usd_0"
            field_customer = "custom_usd_0"
            field_settings = "usd0"
        else:
            field_history = "local_1"
            field_customer = "custom_local1"
            field_settings = "local1"

    t_date = getdate(target_date)
    first_day = getdate(f"{t_date.year}-{t_date.month:02d}-01")
    last_day = add_days(add_months(first_day, 1), -1)

    # --- NAYA LOGIC YAHAN SE SHURU HAI ---
    # Hum cutoff date 'first_day' set kar rahe hain. 
    # Example: Agar May ki invoice ban rahi hai (first_day = 1st May), 
    # toh jo rate 1st May '00:00:00' se pehle set hua tha wahi uthayega (yani 40).
    # Jab June ki banegi (first_day = 1st June), toh 1st May wala naya rate (50) uthayega.
    
    cutoff_date = f"{first_day} 00:00:00"

    rate_records = frappe.db.get_all(
        "Billing Subscription Rate",
        filters=[
            ["customer", "=", customer.name],
            ["custom_changed_on", "<", cutoff_date] # Changed On ke basis par filter
        ],
        fields=["effective_to", field_history],
        order_by="custom_changed_on desc" # Jo sabse latest change hua hai wo pehle aayega
    )
    
    rate = 0.0
    found = False
    for r in rate_records:
        eff_to = r.effective_to
        if not eff_to or getdate(eff_to) >= getdate(first_day):
            rate = float(r[field_history] or 0.0)
            found = True
            break
            
    if not found:
        rate = float(getattr(customer, field_customer, None) or 0.0)
        
    # --- Parent Customer ke liye bhi same naya logic ---
    if (not found or rate == 0.0) and customer.custom_parent_customer:
        parent_doc = frappe.get_doc("Customer", customer.custom_parent_customer)
        parent_records = frappe.db.get_all(
            "Billing Subscription Rate",
            filters=[
                ["customer", "=", parent_doc.name],
                ["custom_changed_on", "<", cutoff_date] # Yahan bhi Changed On lagaya hai
            ],
            fields=["effective_to", field_history],
            order_by="custom_changed_on desc"
        )
        parent_found = False
        for r in parent_records:
            eff_to = r.effective_to
            if not eff_to or getdate(eff_to) >= getdate(first_day):
                rate = float(r[field_history] or 0.0)
                parent_found = True
                break
        if not parent_found:
            rate = float(getattr(parent_doc, field_customer, None) or 0.0)
            
    if rate == 0.0:
        global_val = frappe.db.get_single_value("Fleet Billing Settings", field_settings)
        rate = float(global_val or 0.0)
        
    return rate, field_settings.upper()

@frappe.whitelist()
def check_charge_subscription(customer, vehicle_name, item_code, b_y, b_m, inst_y, inst_m, install_date):
    if isinstance(customer, str):
        customer = frappe.get_doc("Customer", customer)
        
    install_date = getdate(install_date)
    is_onboarding_month = (b_y == inst_y and b_m == inst_m)
    charge_subscription = True
    
    if is_onboarding_month:
        install_cutoff = int(customer.custom_installation_cutoff_day or 15)
        if install_date.day > install_cutoff:
            charge_subscription = False
            
    if charge_subscription:
        last_act_docs = frappe.db.get_all(
            "Vehicle Activity Details",
            filters={"vehicle": vehicle_name, "item": item_code},
            fields=["last_activity_date"],
            order_by="last_activity_date desc",
            limit=1
        )
        last_act_date = last_act_docs[0].last_activity_date if last_act_docs else None
        
        if last_act_date:
            last_act_date = getdate(last_act_date)
            act_y = last_act_date.year
            act_m = last_act_date.month
            
            if (b_y > act_y) or (b_y == act_y and b_m > act_m):
                charge_subscription = False
            elif b_y == act_y and b_m == act_m:
                active_cutoff = int(customer.custom_active_satus_cutoff_day or 15)
                if last_act_date.day <= active_cutoff:
                    charge_subscription = False
        else:
            charge_subscription = False
            
    rate = 0.0
    if charge_subscription:
        target_date = f"{b_y}-{str(b_m).zfill(2)}-01"
        month_end = add_days(add_months(getdate(target_date), 1), -1)
        v_class = get_vehicle_classification(vehicle_name, month_end)
        billing_currency = get_customer_billing_currency(customer)
        res_rate = get_subscription_rate(customer, v_class, billing_currency, target_date)
        rate = res_rate[0] if isinstance(res_rate, tuple) else res_rate
            
    return charge_subscription, rate


@frappe.whitelist()
def generate_customer_invoice(customer_id, from_date=None, to_date=None, vehicles=None, is_partial=False):
    target_customer = frappe.get_doc("Customer", customer_id)
    current_date = getdate()
    
    if from_date:
        from_date = getdate(from_date)
    if to_date:
        to_date = getdate(to_date)
        
    is_partial = True if (is_partial == True or is_partial in ["True", "1", 1]) else False
    
    frequency_months = None
    if target_customer.custom_parent_customer:
        parent_freq = frappe.db.get_value("Customer", target_customer.custom_parent_customer, "custom_invoice_frequency_months")
        if parent_freq:
            frequency_months = int(parent_freq)
    if not frequency_months and target_customer.custom_invoice_frequency_months:
        frequency_months = int(target_customer.custom_invoice_frequency_months)
    if not frequency_months:
        frequency_months = 1

    last_billed_upto = target_customer.custom_last_billed_upto_date
    
    customers_to_bill = [target_customer]
    parent_customer_id = None
    if not target_customer.custom_parent_customer:
        parent_customer_id = target_customer.name
        children = frappe.get_all("Customer", filters={"custom_parent_customer": target_customer.name}, fields=["name"])
        for child in children:
            customers_to_bill.append(frappe.get_doc("Customer", child.name))
    else:
        parent_customer_id = target_customer.custom_parent_customer

    customer_map = {c.name: c for c in customers_to_bill}
    all_customer_ids = list(customer_map.keys())

    if vehicles:
        if isinstance(vehicles, str):
            vehicles = json.loads(vehicles)
        linked_vehicles = frappe.get_all("Vehicle", filters={"name": ["in", vehicles]}, fields=["name", "custom_customer", "custom_branch", "model"])
    else:
        linked_vehicles = frappe.get_all("Vehicle", filters={"custom_customer": ["in", all_customer_ids]}, fields=["name", "custom_customer", "custom_branch", "model"])
        
    if not linked_vehicles:
        return {"status": "error", "message": f"No vehicles linked to customer {customer_id} or its children."}
        
    earliest_install_date = None
    vehicle_docs = {}
    for vehicle in linked_vehicles:
        doc = frappe.get_doc("Vehicle", vehicle.name)
        vehicle_docs[vehicle.name] = doc
        if not from_date or not to_date:
            for row in doc.get("custom_vehicle_item", []):
                if row.status == "Installed" and row.date:
                    r_date = getdate(row.date)
                    if not earliest_install_date or r_date < earliest_install_date:
                        earliest_install_date = r_date

    if from_date and to_date:
        invoice_start_date = from_date
        invoice_end_date = to_date
        
        start_y = invoice_start_date.year
        start_m = invoice_start_date.month
        end_y = invoice_end_date.year
        end_m = invoice_end_date.month
        frequency_months = (end_y - start_y) * 12 + (end_m - start_m) + 1
    else:
        if last_billed_upto:
            invoice_start_date = add_days(getdate(last_billed_upto), 1)
        elif earliest_install_date:
            invoice_start_date = earliest_install_date
        else:
            invoice_start_date = current_date

        invoice_end_date = add_days(add_months(invoice_start_date, frequency_months), -1)

    billing_months = []
    start_y = invoice_start_date.year
    start_m = invoice_start_date.month
    
    for i in range(frequency_months):
        m = start_m + i
        y = start_y
        while m > 12:
            m -= 12
            y += 1
        billing_months.append({"year": y, "month": m, "label": calendar.month_name[m]})

    customer_modes = {}
    for c in customers_to_bill:
        mode = c.custom_invoice_generation_mode
        if not mode:
            if c.custom_parent_customer:
                mode = frappe.db.get_value("Customer", c.custom_parent_customer, "custom_invoice_generation_mode")
        if not mode:
            mode = "Per Customer"
        customer_modes[c.name] = mode

    usd_to_local = float(frappe.db.get_single_value("Fleet Billing Settings", "usd_to_local") or 1.0)
    billing_items = []

    for vehicle in linked_vehicles:
        vehicle_doc = vehicle_docs[vehicle.name]
        v_customer_id = vehicle.custom_customer
        v_branch = vehicle.custom_branch
        
        billing_customer_id = v_customer_id
        if v_branch:
            branch_mapped = False
            for c_name, c_doc in customer_map.items():
                if c_doc.custom_parent_customer:
                    child_branches = [row.branch for row in c_doc.get("branches", [])]
                    if v_branch in child_branches:
                        billing_customer_id = c_name
                        branch_mapped = True
                        break
            if not branch_mapped:
                for c_name, c_doc in customer_map.items():
                    if c_doc.custom_parent_customer:
                        if c_name == v_branch or c_doc.customer_name == v_branch:
                            billing_customer_id = c_name
                            break
                            
        if parent_customer_id and billing_customer_id != target_customer.name:
            is_child = False
            if not target_customer.custom_parent_customer:
                parent_of_billing = frappe.db.get_value("Customer", billing_customer_id, "custom_parent_customer")
                if parent_of_billing == target_customer.name:
                    is_child = True
            if not is_child:
                continue
            
        v_customer = customer_map.get(billing_customer_id)
        if not v_customer:
            continue
            
        original_customer_id = v_customer_id
        v_customer_id = billing_customer_id
            
        tpin = None
        if v_branch:
            for row in v_customer.get("branches", []):
                if row.branch == v_branch and row.tpin:
                    tpin = row.tpin
                    break
            if not tpin:
                tpin = frappe.db.get_value("Customer Branch", v_branch, "tpin")
        if not tpin:
            tpin = v_customer.custom_tpin
        
        billing_currency = get_customer_billing_currency(v_customer)
        
        for b_month in billing_months:
            b_y = b_month["year"]
            b_m = b_month["month"]
            target_date = f"{b_y}-{str(b_m).zfill(2)}-01"
            
            month_start = getdate(target_date)
            month_end = add_days(add_months(month_start, 1), -1)
            
            v_last_billed = frappe.db.get_value("Vehicle", vehicle.name, "custom_last_billed_upto_date")
            if v_last_billed and getdate(v_last_billed) >= month_end:
                continue
            
            v_class = get_vehicle_classification(vehicle.name, month_end)
            
            if billing_currency == "BOTH":
                if v_class == "CB":
                    inv_currency_mode = "USD"
                    inv_currency = "USD"
                    inv_vehicle_group = "CB"
                else:
                    inv_currency_mode = "LOCAL"
                    inv_currency = "LOCAL"
                    inv_vehicle_group = "Local"
            elif billing_currency == "USD":
                inv_currency_mode = "USD"
                inv_currency = "USD"
                inv_vehicle_group = None
            else:
                inv_currency_mode = "LOCAL"
                inv_currency = "LOCAL"
                inv_vehicle_group = None
            
            month_activities = frappe.db.get_all(
                "Vehicle Activity Details",
                filters={
                    "vehicle": vehicle.name,
                    "customer": original_customer_id,
                    "last_activity_date": ["between", [month_start, month_end]]
                },
                fields=["item", "last_activity_date"],
                order_by="last_activity_date desc"
            )
            
            items_in_month = {}
            for act in month_activities:
                if act.item not in items_in_month:
                    items_in_month[act.item] = act.last_activity_date
            
            for row in vehicle_doc.get("custom_vehicle_item", []):
                if row.status == "Installed" and row.date:
                    inst_date = getdate(row.date)
                    if inst_date >= month_start and inst_date <= month_end:
                        if row.item not in items_in_month:
                            items_in_month[row.item] = None
                        
            for item, last_act_date in items_in_month.items():
                first_install = frappe.db.get_all(
                    "GPS Installation Status Log",
                    filters={
                        "vehicle": vehicle.name,
                        "item": item,
                        "event_type": "Installed"
                    },
                    fields=["event_date"],
                    order_by="event_date asc, creation asc, name asc",
                    limit=1
                )
                
                install_date = None
                if first_install:
                    install_date = getdate(first_install[0].event_date)
                else:
                    row_dates = [getdate(r.date) for r in vehicle_doc.get("custom_vehicle_item", []) if r.item == item and r.date]
                    if row_dates:
                        install_date = row_dates[0]
                
                if not install_date:
                    install_date = month_start
                    
                status_log = frappe.db.get_all(
                    "GPS Installation Status Log",
                    filters={
                        "vehicle": vehicle.name,
                        "item": item,
                        "event_date": ["<=", month_end]
                    },
                    fields=["event_type", "event_date"],
                    order_by="event_date desc, creation desc, name desc",
                    limit=1
                )

                is_removed_in_month = 0
                if status_log and status_log[0].event_type == "Removed":
                    rem_date = getdate(status_log[0].event_date)
                    if rem_date < month_start:
                        continue
                    else:
                        is_removed_in_month = 1
                else:
                    for v_item_row in vehicle_doc.get("custom_vehicle_item", []):
                        if v_item_row.item == item and getattr(v_item_row, "status", "") == "Removed" and v_item_row.date:
                            rem_row_date = getdate(v_item_row.date)
                            if rem_row_date < month_start:
                                is_removed_in_month = -1
                            elif month_start <= rem_row_date <= month_end:
                                is_removed_in_month = 1
                    if is_removed_in_month == -1:
                        continue

                if is_removed_in_month == 1:
                    has_newer_active_item = False
                    for v_row in vehicle_doc.get("custom_vehicle_item", []):
                        if v_row.item != item and getattr(v_row, "status", "") == "Installed":
                            has_newer_active_item = True
                            break
                    if has_newer_active_item:
                        continue

                item_is_removed_flag = 0
                all_removal_logs = frappe.db.get_all(
                    "GPS Installation Status Log",
                    filters={"vehicle": vehicle.name, "item": item, "event_type": "Removed"},
                    fields=["event_date"], limit=1
                )
                if all_removal_logs:
                    if getdate(all_removal_logs[0].event_date) >= month_start:
                        item_is_removed_flag = 1
                else:
                    for v_item_row in vehicle_doc.get("custom_vehicle_item", []):
                        if v_item_row.item == item and getattr(v_item_row, "status", "") == "Removed" and v_item_row.date:
                            if getdate(v_item_row.date) >= month_start:
                                item_is_removed_flag = 1
                    
                inst_y = install_date.year
                inst_m = install_date.month
                
                if (b_y > inst_y) or (b_y == inst_y and b_m >= inst_m):
                    
                    # --- CONDITION A: INSTALLATION CHARGE ---
                    if b_y == inst_y and b_m == inst_m:
                        item_model = frappe.db.get_value("Item", item, "custom_model") if item else None
                        search_models = [m for m in [vehicle.model, item_model] if m]
                        rate = 0.0

                        # 1. Check Customer Component Price History
                        for m_name in search_models:
                            latest_price_log = frappe.db.get_all("Customer Component Price History",
                                filters={"customer": v_customer_id, "model": m_name, "changed_on": ["<=", install_date]},
                                fields=["rate"], order_by="changed_on desc", limit=1)
                            if latest_price_log and latest_price_log[0].get("rate"):
                                rate = float(latest_price_log[0].rate)
                                break

                        # 2. Fallback: Check Customer Component Price UI table directly on Customer doc
                        if rate == 0.0:
                            for m_name in search_models:
                                cust_p_rows = frappe.db.get_all("Customer Component Price",
                                    filters={"parent": v_customer_id, "model": m_name},
                                    fields=["customer_price", "effective_from"], order_by="idx asc", limit=1)
                                if cust_p_rows and cust_p_rows[0].get("customer_price"):
                                    eff_f = cust_p_rows[0].get("effective_from")
                                    if not eff_f or getdate(eff_f) <= install_date:
                                        rate = float(cust_p_rows[0].customer_price)
                                        break

                        # 3. Fallback: Check Parent Customer Price History
                        if rate == 0.0 and v_customer.custom_parent_customer:
                            for m_name in search_models:
                                parent_price_log = frappe.db.get_all("Customer Component Price History",
                                    filters={"customer": v_customer.custom_parent_customer, "model": m_name, "changed_on": ["<=", install_date]},
                                    fields=["rate"], order_by="changed_on desc", limit=1)
                                if parent_price_log and parent_price_log[0].get("rate"):
                                    rate = float(parent_price_log[0].rate)
                                    break

                        # 4. Fallback: Check Parent Customer Component Price UI table directly
                        if rate == 0.0 and v_customer.custom_parent_customer:
                            for m_name in search_models:
                                p_cust_p_rows = frappe.db.get_all("Customer Component Price",
                                    filters={"parent": v_customer.custom_parent_customer, "model": m_name},
                                    fields=["customer_price", "effective_from"], order_by="idx asc", limit=1)
                                if p_cust_p_rows and p_cust_p_rows[0].get("customer_price"):
                                    eff_f = p_cust_p_rows[0].get("effective_from")
                                    if not eff_f or getdate(eff_f) <= install_date:
                                        rate = float(p_cust_p_rows[0].customer_price)
                                        break
                        
                        if inv_currency == "LOCAL":
                            rate = rate * usd_to_local
                            
                        billing_items.append({
                            "v_customer_id": v_customer_id,
                            "v_branch": v_branch,
                            "tpin": tpin,
                            "inv_currency_mode": inv_currency_mode,
                            "inv_currency": inv_currency,
                            "inv_vehicle_group": inv_vehicle_group,
                            "vehicle_classification": v_class,
                            "invoice_item": {
                                "custom_billing_month": target_date,
                                "item_code": item, "qty": 1, "custom_is_installation": 1, "custom_is_removed": item_is_removed_flag,
                                "custom_vehicle": vehicle.name,
                                "custom_registration_number": vehicle.license_plate or vehicle.name,
                                "custom_billing_month_label": b_month["label"], 
                                "custom_original_rate": rate,
                                "custom_final_rate": rate,
                                "custom_billing_decision": "Chargeable",
                                "custom_included": 1,
                                "custom_waived": 0,
                                "custom_waiver_reason": "",
                                "custom_vehicle_type": "CB" if v_class == "CB" else ("LOCAL" if v_class in ["Local", "LOCAL"] else ""),
                                "custom_comment": "",
                                "custom_last_activity_date": None,
                                "description": f"Installation Charge ({b_month['label']}) - {vehicle.name}"
                            }
                        })
                        
                    # --- CONDITION B: SUBSCRIPTION CHARGE ---
                    itm_type = frappe.db.get_value("Item", item, "custom_item_type")
                    if itm_type != "GPS Device":
                        continue

                    orig_rate, rate_code = get_subscription_rate(v_customer, v_class, billing_currency, target_date)
                    active_cutoff = int(v_customer.custom_active_satus_cutoff_day or 15)
                    is_partial_billing = is_partial
                    
                    is_onboarding_month = (b_y == inst_y and b_m == inst_m)
                    charge_subscription = True
                    waiver_reason = ""
                    
                    if is_partial_billing:
                        total_days_in_month = (month_end - month_start).days + 1
                        start_billing_date = max(month_start, install_date)
                        
                        removal_date = None
                        if status_log and status_log[0].event_type == "Removed":
                            r_dt = getdate(status_log[0].event_date)
                            if month_start <= r_dt <= month_end:
                                removal_date = r_dt
                        if not removal_date:
                            for v_item_row in vehicle_doc.get("custom_vehicle_item", []):
                                if v_item_row.item == item and getattr(v_item_row, "status", "") == "Removed" and v_item_row.date:
                                    r_dt = getdate(v_item_row.date)
                                    if month_start <= r_dt <= month_end:
                                        removal_date = r_dt
                                        break
                                        
                        end_billing_date = removal_date if removal_date else month_end
                        
                        if start_billing_date > end_billing_date:
                            charge_subscription = False
                            waiver_reason = "Not active in this month"
                            final_rate = 0.0
                            billing_decision = "Waived"
                        else:
                            active_days = (end_billing_date - start_billing_date).days + 1
                            final_rate = round(orig_rate * (float(active_days) / float(total_days_in_month)), 2)
                            billing_decision = "Chargeable"
                    else:
                        if is_onboarding_month:
                            install_cutoff = int(v_customer.custom_installation_cutoff_day or 15)
                            if install_date.day > install_cutoff:
                                charge_subscription = False
                                waiver_reason = "Installation date after cutoff"
                                
                        if charge_subscription:
                            if last_act_date:
                                last_act_date_val = getdate(last_act_date)
                                act_y = last_act_date_val.year
                                act_m = last_act_date_val.month
                                
                                if (b_y > act_y) or (b_y == act_y and b_m > act_m):
                                    charge_subscription = False
                                    waiver_reason = "Last activity in prior month"
                                elif b_y == act_y and b_m == act_m:
                                    if last_act_date_val.day <= active_cutoff:
                                        charge_subscription = False
                                        waiver_reason = "Last activity before cutoff"
                            else:
                                charge_subscription = False
                                waiver_reason = "No activity recorded"
                                
                        if charge_subscription:
                            final_rate = orig_rate
                            billing_decision = "Chargeable"
                        else:
                            final_rate = 0.0
                            billing_decision = "Waived"

                    if charge_subscription:
                        billing_items.append({
                            "v_customer_id": v_customer_id,
                            "v_branch": v_branch,
                            "tpin": tpin,
                            "inv_currency_mode": inv_currency_mode,
                            "inv_currency": inv_currency,
                            "inv_vehicle_group": inv_vehicle_group,
                            "vehicle_classification": v_class,
                            "invoice_item": {
                                "custom_billing_month": target_date,
                                "item_code": item, 
                                "qty": 1, 
                                "custom_is_subscription": 1, "custom_is_removed": item_is_removed_flag,  
                                "custom_vehicle": vehicle.name,
                                "custom_registration_number": vehicle.license_plate or vehicle.name,
                                "custom_billing_month_label": b_month["label"], 
                                "custom_original_rate": orig_rate,
                                "custom_final_rate": final_rate,
                                "custom_rate_code": rate_code,
                                "custom_billing_decision": billing_decision,
                                "custom_included": 1,
                                "custom_waived": 0,
                                "custom_waiver_reason": "",
                                "custom_vehicle_type": "CB" if v_class == "CB" else ("LOCAL" if v_class in ["Local", "LOCAL"] else ""),
                                "custom_comment": "",
                                "custom_last_activity_date": last_act_date,
                                "custom_active_status_cutoff_day": active_cutoff,
                                "description": f"Subscription Charge ({b_month['label']}) - Vehicle: {vehicle.name}"
                            }
                        })

    if not billing_items:
        return {"status": "error", "message": "No eligible items found for this period."}

    grouped_invoices = {}
    for item in billing_items:
        v_cust_id = item["v_customer_id"]
        v_br = item["v_branch"]
        tp = item["tpin"]
        inv_curr_mode = item["inv_currency_mode"]
        inv_curr = item["inv_currency"]
        inv_veh_group = item["inv_vehicle_group"]
        
        mode = customer_modes.get(v_cust_id, "Per Customer")
        if mode == "Per Branch" and v_br:
            branch_key = v_br
        else:
            branch_key = None
            
        key = (v_cust_id, branch_key, inv_curr_mode, inv_curr, inv_veh_group)
            
        if key not in grouped_invoices:
            grouped_invoices[key] = {
                "customer": v_cust_id,
                "branch": branch_key,
                "tpin": tp,
                "currency_mode": inv_curr_mode,
                "currency_type": inv_curr,
                "vehicle_group": inv_veh_group,
                "items": [],
                "vehicle_classifications": set()
            }
        grouped_invoices[key]["items"].append(item["invoice_item"])
        if item.get("vehicle_classification"):
            grouped_invoices[key]["vehicle_classifications"].add(item["vehicle_classification"])

    created_invoices = []
    
    company_name = target_customer.represents_company or frappe.defaults.get_user_default("Company")
    if not company_name:
        companies = frappe.get_all("Company", limit=1)
        company_name = companies[0].name if companies else None
    company_currency = frappe.db.get_value("Company", company_name, "default_currency") if company_name else "ZMW"
    if not company_currency:
        company_currency = "ZMW"
        
    for key, group in grouped_invoices.items():
        has_chargeable = False
        for item_data in group["items"]:
            if item_data.get("custom_billing_decision") == "Chargeable" and item_data.get("custom_final_rate", 0.0) > 0.0:
                has_chargeable = True
                break
        if not has_chargeable:
            continue
            
        inv = frappe.new_doc("Sales Invoice")
        inv.customer = group["customer"]
        c_doc = customer_map.get(group["customer"])
        if c_doc:
            inv.custom_custom_email_1 = c_doc.get("email") or c_doc.get("custom_email_1")
            inv.custom_custom_email_2 = c_doc.get("custom_email_2")
            inv.custom_custom_email_3 = c_doc.get("custom_email_3")
            inv.custom_enable_notification = c_doc.get("custom_enable_notification") or 0
        inv.due_date = current_date
        inv.posting_date = current_date
        inv.custom_billing_start_date = invoice_start_date
        inv.custom_billing_end_date = invoice_end_date
        inv.custom_branch = group["branch"]
        inv.custom_tpin = group["tpin"]
        inv.custom_partial_invoice = 1 if is_partial else 0
        curr_mode = group["currency_mode"]
        if curr_mode not in ["USD", "LOCAL"]:
            curr_mode = group["currency_type"] if group["currency_type"] in ["USD", "LOCAL"] else "LOCAL"
        inv.custom_billing_currency_mode = curr_mode
        
        if group["vehicle_group"]:
            inv.custom_vehicle_group = group["vehicle_group"]
        else:
            classes = list(group["vehicle_classifications"])
            if len(classes) > 1:
                inv.custom_vehicle_group = "Mixed"
            elif len(classes) == 1:
                inv.custom_vehicle_group = "CB" if classes[0] == "CB" else "Local"
            else:
                inv.custom_vehicle_group = "Mixed"
                
        if group["currency_type"] == "USD":
            inv.currency = "USD"
            inv.conversion_rate = usd_to_local
            inv.custom_conversion_rate = usd_to_local
        else:
            inv.currency = company_currency
            inv.conversion_rate = 1.0
            inv.custom_conversion_rate = usd_to_local
            
        for item_data in group["items"]:
            inv.append("items", item_data)

        inv.set_missing_values()

        WHITE_COMPANY = "Track and Trace Zambia Limited"
        BLACK_COMPANY = "Track and Trace Zambia LTD (Black)"

        cust_info = frappe.db.get_value(
            "Customer",
            group["customer"],
            ["custom_customer_classification", "custom_conversion_effective_date", "custom_vat_applicable"],
            as_dict=True,
        )
        # check_date = inv.custom_billing_start_date or inv.posting_date
        # check_date = inv.posting_date
        # is_effective_white = False
        # if cust_info and cust_info.custom_customer_classification == "White":
        #     eff_date = cust_info.custom_conversion_effective_date
        #     if not eff_date or getdate(check_date) >= getdate(eff_date):
        #         is_effective_white = True
        #         if not cust_info.custom_vat_applicable:
        #             frappe.db.set_value("Customer", group["customer"], "custom_vat_applicable", 1)
        check_date = inv.posting_date
        is_effective_white = False
        if cust_info and cust_info.custom_customer_classification == WHITE_COMPANY:
            eff_date = cust_info.custom_conversion_effective_date
            if not eff_date or getdate(check_date) >= getdate(eff_date):
                is_effective_white = True
                if not cust_info.custom_vat_applicable:
                    frappe.db.set_value("Customer", group["customer"], "custom_vat_applicable", 1)

        c_name = WHITE_COMPANY if is_effective_white else BLACK_COMPANY
        inv.company = c_name
        target_currency = inv.currency

        debit_to = None
        party_account = frappe.db.sql("""
            SELECT account FROM `tabParty Account`
            WHERE parent = %s AND parenttype = 'Customer' AND company = %s
            AND EXISTS (SELECT name FROM `tabAccount` WHERE name = `tabParty Account`.account AND account_currency = %s)
        """, (group["customer"], c_name, target_currency))
        if party_account:
            debit_to = party_account[0][0]
        else:
            debit_to = frappe.db.get_value(
                "Account",
                {"company": c_name, "account_type": "Receivable", "account_currency": target_currency, "is_group": 0},
                "name",
            )
        if not debit_to:
            debit_to = frappe.db.get_value("Company", c_name, "default_receivable_account")
        if debit_to:
            inv.debit_to = debit_to

        default_income = frappe.db.get_value("Company", c_name, "default_income_account")
        default_expense = frappe.db.get_value("Company", c_name, "default_expense_account")
        default_cc = frappe.db.get_value("Company", c_name, "cost_center")

        for idx, item in enumerate(inv.items, 1):
            item.idx = idx
            item_income = frappe.db.get_value("Item Default", {"parent": item.item_code, "company": c_name}, "income_account")
            item_expense = frappe.db.get_value("Item Default", {"parent": item.item_code, "company": c_name}, "expense_account")
            item.income_account = item_income or default_income
            item.expense_account = item_expense or default_expense
            item.cost_center = default_cc


            if item.custom_final_rate is not None:
                if item.custom_billing_decision == "Waived" or item.custom_final_rate == 0.0:
                    item.price_list_rate = 0.0
                elif item.custom_original_rate is not None:
                    item.price_list_rate = item.custom_original_rate
                else:
                    item.price_list_rate = item.custom_final_rate
                item.rate = item.custom_final_rate
                item.amount = item.custom_final_rate * item.qty

        inv.taxes = []
        if is_effective_white:
            inv.is_taxed_invoice = 1
            vat_account = frappe.db.get_value("Company", c_name, "custom_vat_account")
            if not vat_account:
                vat_account = frappe.db.get_value("Account", {"company": c_name, "account_type": "Tax", "is_group": 0}, "name")
            default_tax_rate = frappe.db.get_single_value("Fleet Billing Settings", "default_vat_rate") or 16.0

            inv.append("taxes", {
                "charge_type": "On Net Total",
                "account_head": vat_account,
                "rate": default_tax_rate,
                "description": "VAT"
            })
        else:
            inv.is_taxed_invoice = 0

        inv.calculate_taxes_and_totals()
            
        # inv.set_missing_values()
        
        # c_name = company_name or inv.company
        # target_currency = inv.currency
        # debit_to = None
        # party_account = frappe.db.sql("""
        #     SELECT account FROM `tabParty Account`
        #     WHERE parent = %s AND parenttype = 'Customer' AND company = %s
        #     AND EXISTS (SELECT name FROM `tabAccount` WHERE name = `tabParty Account`.account AND account_currency = %s)
        # """, (group["customer"], c_name, target_currency))
        # if party_account:
        #     debit_to = party_account[0][0]
        # else:
        #     debit_to = frappe.db.get_value("Account", {"company": c_name, "account_type": "Receivable", "account_currency": target_currency}, "name")
        # if not debit_to:
        #     debit_to = frappe.db.get_value("Company", c_name, "default_receivable_account")
        # if debit_to:
        #     inv.debit_to = debit_to
        
        # for idx, item in enumerate(inv.items, 1):
        #     item.idx = idx
        #     if item.custom_final_rate is not None:
        #         if item.custom_billing_decision == "Waived" or item.custom_final_rate == 0.0:
        #             item.price_list_rate = 0.0
        #         elif item.custom_original_rate is not None:
        #             item.price_list_rate = item.custom_original_rate
        #         else:
        #             item.price_list_rate = item.custom_final_rate
        #         item.rate = item.custom_final_rate
        #         item.amount = item.custom_final_rate * item.qty

        
        # v_cust_doc = customer_map.get(group["customer"])

        # vat_account = frappe.db.get_value("Company", company_name, "custom_vat_account")
        
        # if v_cust_doc and v_cust_doc.custom_vat_applicable:
        #     default_tax_rate = frappe.db.get_single_value("Fleet Billing Settings", "default_vat_rate") or 0.0
        #     final_account_head = vat_account if vat_account else "TDS - S"
            
        #     inv.append("taxes", {
        #         "charge_type": "On Net Total",
        #         "account_head": final_account_head,
        #         "rate": default_tax_rate,
        #         "description": "Tax Deduction"
        #     })
            
        # inv.calculate_taxes_and_totals()
        
        for idx, item in enumerate(inv.items, 1):
            item.idx = idx
        
        if inv.get("payment_schedule"):
            dates = [str(ps.due_date) for ps in inv.payment_schedule if ps.due_date]
            if len(dates) != len(set(dates)):
                payment_schedule_map = {}
                for ps in inv.payment_schedule:
                    d = str(ps.due_date)
                    if d in payment_schedule_map:
                        payment_schedule_map[d]["payment_amount"] += float(ps.payment_amount or 0)
                        payment_schedule_map[d]["outstanding_amount"] += float(ps.outstanding_amount or 0)
                    else:
                        payment_schedule_map[d] = {
                            "due_date": ps.due_date,
                            "invoice_portion": float(ps.invoice_portion or 0),
                            "payment_amount": float(ps.payment_amount or 0),
                            "outstanding_amount": float(ps.outstanding_amount or 0)
                        }
                inv.payment_schedule = []
                total_amount = sum(v["payment_amount"] for v in payment_schedule_map.values())
                for d, data in payment_schedule_map.items():
                    inv.append("payment_schedule", {
                        "due_date": data["due_date"],
                        "invoice_portion": round((data["payment_amount"] / total_amount * 100), 2) if total_amount else 100.0,
                        "payment_amount": data["payment_amount"],
                        "outstanding_amount": data["outstanding_amount"]
                    })
        
        if inv.currency == "USD":
            inv.custom_local_equivalent_amount = inv.grand_total * usd_to_local
        else:
            inv.custom_local_equivalent_amount = inv.grand_total
            
        fleet_json_data = {}
        cb_fleet_json_data = {}
        installation_json_data = []

        for item_row in inv.items:
            reg_no = getattr(item_row, "custom_registration_number", None) or ""
            item_code = item_row.item_code
            v_type = (getattr(item_row, "custom_vehicle_type", "") or "").upper()
            is_inst = getattr(item_row, "custom_is_installation", 0)

            if is_inst:
                v_name = getattr(item_row, "custom_vehicle", None) or reg_no
                v_inst_date = None
                if v_name and frappe.db.exists("Vehicle", v_name):
                    v_item_dates = frappe.db.get_all("Vehicle Item", filters={"parent": v_name, "item": item_code}, fields=["date"], order_by="date asc", limit=1)
                    if not v_item_dates:
                        v_item_dates = frappe.db.get_all("Vehicle Item", filters={"parent": v_name, "status": "Installed"}, fields=["date"], order_by="date asc", limit=1)
                    if v_item_dates and v_item_dates[0].date:
                        v_inst_date = str(v_item_dates[0].date)
                    else:
                        v_log = frappe.db.get_all("GPS Installation Status Log", filters={"vehicle": v_name, "event_type": "Installed"}, fields=["event_date"], order_by="event_date asc", limit=1)
                        if v_log and v_log[0].event_date:
                            v_inst_date = str(v_log[0].event_date)

                if not v_inst_date:
                    v_inst_date = str(invoice_start_date)

                item_details = frappe.db.get_value("Item", item_code, ["custom_item_type", "brand", "custom_model"], as_dict=True) or {}
                item_type_val = item_details.get("custom_item_type") or frappe.db.get_value("Item", item_code, "item_group") or ""
                model_val = item_details.get("custom_model") or ""

                installation_json_data.append({
                    "license_plate": reg_no,
                    "item_type": item_type_val,
                    "code": item_code,
                    "brand": item_details.get("brand", ""),
                    "model": model_val,
                    "rate": item_row.rate,
                    "original_rate": getattr(item_row, "custom_original_rate", item_row.rate),
                    "installation_date": v_inst_date,
                    "active": 1,
                    "is_installation_charged": 1 if getattr(item_row, "custom_billing_decision", "") == "Chargeable" else 0,
                    "billing_decision": getattr(item_row, "custom_billing_decision", "")
                })
            elif v_type in ["LOCAL", "CB"]:
                v_name = getattr(item_row, "custom_vehicle", None) or reg_no
                v_inst_date = None
                if v_name and frappe.db.exists("Vehicle", v_name):
                    v_item_dates = frappe.db.get_all("Vehicle Item", filters={"parent": v_name, "status": "Installed"}, fields=["date"], order_by="date asc", limit=1)
                    if v_item_dates and v_item_dates[0].date:
                        v_inst_date = str(v_item_dates[0].date)
                    else:
                        v_log = frappe.db.get_all("GPS Installation Status Log", filters={"vehicle": v_name, "event_type": "Installed"}, fields=["event_date"], order_by="event_date asc", limit=1)
                        if v_log and v_log[0].event_date:
                            v_inst_date = str(v_log[0].event_date)
                
                if not v_inst_date:
                    v_inst_date = str(invoice_start_date)

                last_act = getattr(item_row, "custom_last_activity_date", None)
                last_act_str = str(last_act) if last_act else ""
                
                # Build month keys for JS billing UI
                month_keys = {}
                if last_act_str:
                    b_month_date = getattr(item_row, "custom_billing_month", None)
                    if b_month_date:
                        b_month_date = getdate(b_month_date)
                        month_abbrev = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"][b_month_date.month - 1]
                        year_short = str(b_month_date.year)[-2:]
                        m_key = f"{month_abbrev}_{year_short}"
                        month_keys[f"{m_key}_last_activity_date"] = last_act_str
                        month_keys[f"{m_key}_previous_activity_date"] = last_act_str

                if v_type == "LOCAL" and reg_no:
                    if reg_no not in fleet_json_data:
                        fleet_json_data[reg_no] = {
                            "device_number": item_code,
                            "fleet_number": "",
                            "registration_number": reg_no,
                            "vehicle_no": reg_no,
                            "date_of_installation": v_inst_date,
                            "comments": getattr(item_row, "custom_comment", "") or "",
                            "last_activity_date": last_act_str,
                            "previous_activity_date": last_act_str
                        }
                        fleet_json_data[reg_no].update(month_keys)
                    else:
                        if last_act_str:
                            fleet_json_data[reg_no]["last_activity_date"] = last_act_str
                            fleet_json_data[reg_no]["previous_activity_date"] = last_act_str
                            fleet_json_data[reg_no].update(month_keys)
                            
                elif v_type == "CB" and reg_no:
                    if reg_no not in cb_fleet_json_data:
                        cb_fleet_json_data[reg_no] = {
                            "device_number": item_code,
                            "fleet_number": "",
                            "registration_number": reg_no,
                            "vehicle_no": reg_no,
                            "date_of_installation": v_inst_date,
                            "comments": getattr(item_row, "custom_comment", "") or "",
                            "last_activity_date": last_act_str,
                            "previous_activity_date": last_act_str
                        }
                        cb_fleet_json_data[reg_no].update(month_keys)
                    else:
                        if last_act_str:
                            cb_fleet_json_data[reg_no]["last_activity_date"] = last_act_str
                            cb_fleet_json_data[reg_no]["previous_activity_date"] = last_act_str
                            cb_fleet_json_data[reg_no].update(month_keys)

        inv.custom_fleet_data_json = json.dumps(list(fleet_json_data.values()))
        inv.custom_cb_fleet_data_json = json.dumps(list(cb_fleet_json_data.values()))
        inv.custom_installation_data_json = json.dumps(installation_json_data)

    #     inv.insert(ignore_permissions=True)
    #     created_invoices.append(inv.name)
    #     if inv.custom_billing_end_date and not inv.custom_partial_invoice:
    #         c_date = frappe.db.get_value("Customer", inv.customer, "custom_last_billed_upto_date")
    #         if not c_date or getdate(inv.custom_billing_end_date) > getdate(c_date):
    #             frappe.db.set_value("Customer", inv.customer, "custom_last_billed_upto_date", inv.custom_billing_end_date)

    # if not created_invoices:
    #     return {"status": "success", "message": "No invoices generated as all items in this period were waived."}
    
    # return {"status": "success", "message": f"Invoices generated successfully: {', '.join(created_invoices)}"}
        inv.insert(ignore_permissions=True)
        created_invoices.append(inv.name)
        if inv.custom_billing_end_date and not inv.custom_partial_invoice:
            c_date = frappe.db.get_value("Customer", inv.customer, "custom_last_billed_upto_date")
            if not c_date or getdate(inv.custom_billing_end_date) > getdate(c_date):
                frappe.db.set_value("Customer", inv.customer, "custom_last_billed_upto_date", inv.custom_billing_end_date)

    if len(created_invoices) > 1:
        from fleet.fleet.doctype.billing_audit_log.billing_audit_log import log_billing_event

        for inv_name in created_invoices:
            log_billing_event(
                reference_doctype="Sales Invoice",
                reference_name=inv_name,
                event_type="Transaction Split",
                new_value={
                    "customer": customer_id,
                    "split_group_invoices": created_invoices,
                    "total_split_count": len(created_invoices),
                },
                remarks=f"Auto-split billing run into {len(created_invoices)} invoices ({', '.join(created_invoices)})",
            )

    if not created_invoices:
        return {"status": "success", "message": "No invoices generated as all items in this period were waived."}
    
    return {"status": "success", "message": f"Invoices generated successfully: {', '.join(created_invoices)}"}



@frappe.whitelist()
def on_sales_invoice_submit(doc, method=None):
    if not doc.custom_billing_end_date:
        return

    for item in doc.items:
        if item.custom_vehicle:
            v_date = frappe.db.get_value("Vehicle", item.custom_vehicle, "custom_last_billed_upto_date")
            if not v_date or getdate(doc.custom_billing_end_date) > getdate(v_date):
                frappe.db.set_value("Vehicle", item.custom_vehicle, "custom_last_billed_upto_date", doc.custom_billing_end_date)
                
    if not doc.custom_partial_invoice:
        c_date = frappe.db.get_value("Customer", doc.customer, "custom_last_billed_upto_date")
        if not c_date or getdate(doc.custom_billing_end_date) > getdate(c_date):
            frappe.db.set_value("Customer", doc.customer, "custom_last_billed_upto_date", doc.custom_billing_end_date)


@frappe.whitelist()
def before_sales_invoice_submit(doc, method=None):
    for idx, item in enumerate(doc.items, 1):
        item.idx = idx

    if doc.get("payment_schedule"):
        dates = [str(ps.due_date) for ps in doc.payment_schedule if ps.due_date]
        if len(dates) != len(set(dates)):
            payment_schedule_map = {}
            for ps in doc.payment_schedule:
                d = str(ps.due_date)
                if d in payment_schedule_map:
                    payment_schedule_map[d]["payment_amount"] += float(ps.payment_amount or 0)
                    payment_schedule_map[d]["outstanding_amount"] += float(ps.outstanding_amount or 0)
                else:
                    payment_schedule_map[d] = {
                        "due_date": ps.due_date,
                        "invoice_portion": float(ps.invoice_portion or 0),
                        "payment_amount": float(ps.payment_amount or 0),
                        "outstanding_amount": float(ps.outstanding_amount or 0)
                    }
            doc.payment_schedule = []
            total_amount = sum(v["payment_amount"] for v in payment_schedule_map.values())
            for d, data in payment_schedule_map.items():
                doc.append("payment_schedule", {
                    "due_date": data["due_date"],
                    "invoice_portion": round((data["payment_amount"] / total_amount * 100), 2) if total_amount else 100.0,
                    "payment_amount": data["payment_amount"],
                    "outstanding_amount": data["outstanding_amount"]
                })

    doc.calculate_taxes_and_totals()
    
    usd_to_local = float(frappe.db.get_single_value("Fleet Billing Settings", "usd_to_local") or 1.0)
    if doc.currency == "USD":
        doc.custom_local_equivalent_amount = doc.grand_total * usd_to_local
    else:
        doc.custom_local_equivalent_amount = doc.grand_total


@frappe.whitelist()
def check_tpin_existence(tpin, docname=None, doc_type="Customer"):
    if not tpin:
        return {"exists": False}
        
    customer_filters = {"custom_tpin": tpin}
    if doc_type == "Customer" and docname:
        customer_filters["name"] = ["!=", docname]
        
    existing_customer = frappe.db.get_value("Customer", customer_filters, "name")
    if existing_customer:
        return {
            "exists": True, 
            "doctype": "Customer", 
            "docname": existing_customer,
            "type": "Customer",
            "name": existing_customer
        }
        
    branch_filters = {"tpin": tpin}
    if doc_type == "Customer Branch" and docname:
        branch_filters["name"] = ["!=", docname]
        
    existing_branch = frappe.db.get_value("Customer Branch", branch_filters, ["name", "customer"], as_dict=True)
    if existing_branch:
        return {
            "exists": True, 
            "doctype": "Customer Branch", 
            "docname": existing_branch.name, 
            "parent_customer": existing_branch.customer,
            "type": "Customer Branch",
            "name": existing_branch.name,
            "customer": existing_branch.customer
        }
        
    return {"exists": False}


@frappe.whitelist()
def get_default_billing_start_date(customer_id):
    customer = frappe.get_doc("Customer", customer_id)
    if customer.custom_last_billed_upto_date:
        return add_days(getdate(customer.custom_last_billed_upto_date), 1)
        
    customer_ids = [customer_id]
    child_customers = frappe.db.get_all("Customer", filters={"custom_parent_customer": customer_id}, fields=["name"])
    customer_ids.extend([c.name for c in child_customers])
    
    vehicles = frappe.get_all("Vehicle", filters={"custom_customer": ["in", customer_ids]}, fields=["name"])
    if not vehicles:
        return None
        
    earliest_date = None
    logs = frappe.db.get_all(
        "GPS Installation Status Log",
        filters={"vehicle": ["in", [v.name for v in vehicles]], "event_type": "Installed"},
        fields=["event_date"],
        order_by="event_date asc",
        limit=1
    )
    if logs:
        earliest_date = getdate(logs[0].event_date)
        
    for v in vehicles:
        v_doc = frappe.get_doc("Vehicle", v.name)
        for row in v_doc.get("custom_vehicle_item", []):
            if row.status == "Installed" and row.date:
                r_date = getdate(row.date)
                if not earliest_date or r_date < earliest_date:
                    earliest_date = r_date
                    
    if earliest_date:
        return earliest_date
        
    earliest_creation = None
    for v in vehicles:
        v_creation = frappe.db.get_value("Vehicle", v.name, "creation")
        if v_creation:
            v_c_date = getdate(v_creation)
            if not earliest_creation or v_c_date < earliest_creation:
                earliest_creation = v_c_date
                
    return earliest_creation

# @frappe.whitelist()
# def process_automatic_billing():
#     # current_date = getdate(today())
#     current_date = getdate("2026-05-01")

#     eligible_customers = frappe.get_all(
#         "Customer",
#         filters={
#             "disabled": 0 
#         },
#         fields=[
#             "name", 
#             "custom_last_billed_upto_date", 
#             "custom_invoice_frequency_months", 
#             "custom_ignore_billing_cycle"
#         ]
#     )
    
#     for cust in eligible_customers:
#         freq_months = int(cust.custom_invoice_frequency_months or 1)
#         last_billed = cust.custom_last_billed_upto_date
#         ignore_cycle = cust.custom_ignore_billing_cycle
        
#         if ignore_cycle:
#             # ==========================================================
#             # SCENARIO 2: Dynamic Anniversary Billing (e.g. 1-Sep to 1-Sep)
#             # ==========================================================
            
#             if last_billed:
#                 cycle_start_date = add_days(getdate(last_billed), 1)
#             else:
#                 # Yahan aapka existing function call kiya hai!
#                 default_start = get_default_billing_start_date(cust.name)
                
#                 if not default_start:
#                     continue # Agar koi history hi nahi mili, toh skip karo
                    
#                 cycle_start_date = getdate(default_start)

#             next_billing_date = add_months(cycle_start_date, freq_months)
#             cycle_end_date = add_days(next_billing_date, -1)

#             if current_date >= next_billing_date:
#                 try:
#                     generate_customer_invoice(
#                         customer_id=cust.name,
#                         from_date=cycle_start_date,
#                         to_date=cycle_end_date
#                     )
#                     frappe.db.commit()
#                 except Exception as e:
#                     frappe.db.rollback()
#                     frappe.log_error(f"Dynamic Auto Billing failed for {cust.name}: {str(e)}", "Automatic Fleet Billing Error")
                    
#         else:
#             # ==========================================================
#             # SCENARIO 1: Fixed Calendar Month Billing (Jan, Apr, Jul, Oct...)
#             # ==========================================================
            
#             triggers = {
#                 1: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12],
#                 2: [1, 3, 5, 7, 9, 11],  
#                 3: [1, 4, 7, 10],        
#                 4: [1, 5, 9],            
#                 6: [1, 7],               
#                 12:[1]                  
#             }
            
#             trigger_months = triggers.get(freq_months, [1]) 
            
#             if current_date.month in trigger_months:
#                 first_day_current_month = getdate(f"{current_date.year}-{current_date.month:02d}-01")
#                 cycle_end_date = add_days(first_day_current_month, -1)
                
#                 if last_billed:
#                     cycle_start_date = add_days(getdate(last_billed), 1)
#                 else:
#                     cycle_start_date = add_months(first_day_current_month, -freq_months)
                
#                 if cycle_start_date <= cycle_end_date:
#                     try:
#                         response = generate_customer_invoice(
#                             customer_id=cust.name,
#                             from_date=cycle_start_date,
#                             to_date=cycle_end_date
#                         )
#                         frappe.db.commit()
                        
#                         # [NAYA CHANGE] Agar invoice successful bana hai, toh UI ko turant auto-reload ka signal bhejo
#                         if response and isinstance(response, dict) and response.get("status") == "success":
#                             frappe.publish_realtime("doc_update", {"doctype": "Customer", "name": cust.name})
                            
#                     except Exception as e:
#                         frappe.db.rollback()
#                         frappe.log_error(f"Fixed Auto Billing failed for {cust.name}: {str(e)}", "Automatic Fleet Billing Error")

import frappe
from frappe.utils import getdate, today, add_days, add_months

@frappe.whitelist()
def process_automatic_billing(billing_date=None, customer=None):
    # Agar parameter me date aayi hai toh wo use karein, warna aaj ki date lein
    if billing_date:
        current_date = getdate(billing_date)
    else:
        current_date = getdate(today())

    # Dynamically filters set karna
    filters = {
        "disabled": 0 
    }
    
    # Agar specific customer pass kiya gaya hai, toh usko filter me add karein
    if customer:
        filters["name"] = customer

    eligible_customers = frappe.get_all(
        "Customer",
        filters=filters,
        fields=[
            "name", 
            "custom_last_billed_upto_date", 
            "custom_invoice_frequency_months", 
            "custom_ignore_billing_cycle"
        ]
    )
    
    for cust in eligible_customers:
        freq_months = int(cust.custom_invoice_frequency_months or 1)
        last_billed = cust.custom_last_billed_upto_date
        ignore_cycle = cust.custom_ignore_billing_cycle
        
        if ignore_cycle:
            # ==========================================================
            # SCENARIO 2: Dynamic Anniversary Billing
            # ==========================================================
            if last_billed:
                cycle_start_date = add_days(getdate(last_billed), 1)
            else:
                from fleet.api.billing import get_default_billing_start_date
                default_start = get_default_billing_start_date(cust.name)
                
                if not default_start:
                    continue
                    
                cycle_start_date = getdate(default_start)

            next_billing_date = add_months(cycle_start_date, freq_months)
            cycle_end_date = add_days(next_billing_date, -1)

            if current_date >= next_billing_date:
                try:
                    from fleet.api.billing import generate_customer_invoice
                    generate_customer_invoice(
                        customer_id=cust.name,
                        from_date=cycle_start_date,
                        to_date=cycle_end_date
                    )
                    frappe.db.commit()
                except Exception as e:
                    frappe.db.rollback()
                    frappe.log_error(f"Dynamic Auto Billing failed for {cust.name}: {str(e)}", "Automatic Fleet Billing Error")
                    
        else:
            # ==========================================================
            # SCENARIO 1: Fixed Calendar Month Billing
            # ==========================================================
            triggers = {
                1: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12],
                2: [1, 3, 5, 7, 9, 11],  
                3: [1, 4, 7, 10],        
                4: [1, 5, 9],            
                6: [1, 7],               
                12:[1]                  
            }
            
            trigger_months = triggers.get(freq_months, [1]) 
            
            if current_date.month in trigger_months:
                first_day_current_month = getdate(f"{current_date.year}-{current_date.month:02d}-01")
                cycle_end_date = add_days(first_day_current_month, -1)
                
                if last_billed:
                    cycle_start_date = add_days(getdate(last_billed), 1)
                else:
                    cycle_start_date = add_months(first_day_current_month, -freq_months)
                
                if cycle_start_date <= cycle_end_date:
                    try:
                        from fleet.api.billing import generate_customer_invoice
                        response = generate_customer_invoice(
                            customer_id=cust.name,
                            from_date=cycle_start_date,
                            to_date=cycle_end_date
                        )
                        frappe.db.commit()
                        
                        if response and isinstance(response, dict) and response.get("status") == "success":
                            frappe.publish_realtime("doc_update", {"doctype": "Customer", "name": cust.name})
                            
                    except Exception as e:
                        frappe.db.rollback()
                        frappe.log_error(f"Fixed Auto Billing failed for {cust.name}: {str(e)}", "Automatic Fleet Billing Error")


# def sync_additional_charges(doc, method=None):
#     doc.items = [d for d in doc.items if not d.get("custom_is_additional_charge")]

#     default_cost_center = frappe.get_cached_value("Company", doc.company, "cost_center")

#     for idx, row in enumerate(doc.get("custom_additional_charges") or [], start=1):
#         if not row.charge_item:
#             frappe.throw(f"Row #{idx}: Additional Charge Item is mandatory.")
#         if not (row.description or "").strip():
#             frappe.throw(f"Row #{idx}: Explicit Description is mandatory for {row.charge_item}.")
#         if (row.amount or 0) <= 0:
#             frappe.throw(f"Row #{idx}: Amount must be greater than zero for {row.charge_item}.")

#         item_details = frappe.db.get_value(
#             "Item",
#             row.charge_item,
#             ["item_name", "stock_uom"],
#             as_dict=True
#         ) or {}

#         income_account = frappe.db.get_value(
#             "Item Default",
#             {"parent": row.charge_item, "company": doc.company},
#             "income_account"
#         )
#         if not income_account:
#             frappe.throw(
#                 f"Row #{idx}: Income GL Account mapping is missing for charge item '{row.charge_item}' under company '{doc.company}'."
#             )

#         row.income_account = income_account

#         doc.append("items", {
#             "item_code": row.charge_item,
#             "item_name": item_details.get("item_name") or row.charge_item,
#             "description": row.description.strip(),
#             "uom": item_details.get("stock_uom") or "Nos",
#             "conversion_factor": 1,
#             "qty": 1,
#             "rate": row.amount,
#             "amount": row.amount,
#             "income_account": income_account,
#             "cost_center": doc.cost_center or default_cost_center,
#             "custom_is_additional_charge": 1
#         })

#     doc.set_missing_values()
#     doc.calculate_taxes_and_totals()


# def sync_additional_charges(doc, method=None):
#     doc.items = [d for d in doc.items if not d.get("custom_is_additional_charge")]

#     default_cost_center = frappe.get_cached_value("Company", doc.company, "cost_center")
#     default_income_account = frappe.get_cached_value("Company", doc.company, "default_income_account")

#     for idx, row in enumerate(doc.get("custom_additional_charges") or [], start=1):
#         if not row.charge_item:
#             frappe.throw(f"Row #{idx}: Additional Charge Item is mandatory.")
#         if not (row.description or "").strip():
#             frappe.throw(f"Row #{idx}: Explicit Description is mandatory for {row.charge_item}.")
#         if (row.amount or 0) <= 0:
#             frappe.throw(f"Row #{idx}: Amount must be greater than zero for {row.charge_item}.")

#         item_details = frappe.db.get_value(
#             "Item",
#             row.charge_item,
#             ["item_name", "stock_uom"],
#             as_dict=True
#         ) or {}

#         income_account = (
#             row.get("income_account")
#             or frappe.db.get_value("Item Default", {"parent": row.charge_item, "company": doc.company}, "income_account")
#             or default_income_account
#         )
#         if not income_account:
#             frappe.throw(
#                 f"Row #{idx}: Income GL Account mapping is missing for charge item '{row.charge_item}' under company '{doc.company}'."
#             )

#         row.income_account = income_account

#         doc.append("items", {
#             "item_code": row.charge_item,
#             "item_name": item_details.get("item_name") or row.charge_item,
#             "description": row.description.strip(),
#             "uom": item_details.get("stock_uom") or "Nos",
#             "conversion_factor": 1,
#             "qty": 1,
#             "rate": row.amount,
#             "amount": row.amount,
#             "income_account": income_account,
#             "cost_center": doc.cost_center or default_cost_center,
#             "custom_is_additional_charge": 1
#         })

#     doc.set_missing_values()
#     doc.calculate_taxes_and_totals()

def get_default_service_charge_item():
    item_code = frappe.db.get_value(
        "Item",
        {"item_group": "Services", "is_stock_item": 0, "disabled": 0},
        "name",
    )
    if item_code:
        return item_code

    if not frappe.db.exists("Item Group", "Services"):
        frappe.get_doc({
            "doctype": "Item Group",
            "item_group_name": "Services",
            "is_group": 0,
        }).insert(ignore_permissions=True)

    service_item = frappe.get_doc({
        "doctype": "Item",
        "item_code": "Additional Service Charge",
        "item_name": "Additional Service Charge",
        "item_group": "Services",
        "stock_uom": "Nos",
        "is_stock_item": 0,
        "include_item_in_manufacturing": 0,
    })
    service_item.insert(ignore_permissions=True)
    return service_item.name


def sync_additional_charges(doc, method=None):
    doc.items = [d for d in doc.items if not d.get("custom_is_additional_charge")]

    if not doc.get("custom_additional_charges"):
        return

    default_service_item = get_default_service_charge_item()
    default_cost_center = frappe.get_cached_value("Company", doc.company, "cost_center")
    default_income_account = frappe.get_cached_value("Company", doc.company, "default_income_account")

    for idx, row in enumerate(doc.get("custom_additional_charges") or [], start=1):
        lumsum_title = (row.get("lumsum") or "").strip()
        if not lumsum_title:
            frappe.throw(f"Row #{idx}: Lumsum title is mandatory in Additional Charges.")
        if not (row.description or "").strip():
            frappe.throw(f"Row #{idx}: Explicit Description is mandatory for {lumsum_title}.")
        if (row.amount or 0) <= 0:
            frappe.throw(f"Row #{idx}: Amount must be greater than zero for {lumsum_title}.")

        row.charge_item = default_service_item

        item_details = frappe.db.get_value(
            "Item",
            default_service_item,
            ["item_name", "stock_uom"],
            as_dict=True
        ) or {}

        row_acc_company = (
            frappe.db.get_value("Account", row.income_account, "company")
            if row.get("income_account")
            else None
        )

        income_account = (
            row.income_account
            if row_acc_company == doc.company
            else (
                frappe.db.get_value(
                    "Item Default",
                    {"parent": default_service_item, "company": doc.company},
                    "income_account",
                )
                or default_income_account
            )
        )
        if not income_account:
            frappe.throw(
                f"Row #{idx}: Income GL Account mapping is missing for '{default_service_item}' under company '{doc.company}'."
            )

        row.income_account = income_account

        doc.append("items", {
            "item_code": default_service_item,
            "item_name": item_details.get("item_name") or default_service_item,
            "description": row.description.strip(),
            "uom": item_details.get("stock_uom") or "Nos",
            "conversion_factor": 1,
            "qty": 1,
            "rate": row.amount,
            "amount": row.amount,
            "income_account": income_account,
            "cost_center": doc.cost_center or default_cost_center,
            "custom_is_additional_charge": 1,
        })

    doc.calculate_taxes_and_totals()