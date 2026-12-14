import frappe
from frappe import _
from frappe.utils import add_days, get_datetime, getdate, nowdate


def execute(filters=None):
    if not set(frappe.get_roles()) & {"System Manager", "Support Team"}:
        frappe.throw(_("Not permitted"), frappe.PermissionError)
    filters = frappe._dict(filters or {})
    start = getdate(filters.get("from_date") or nowdate())
    end = getdate(filters.get("to_date") or start)
    if start > end:
        frappe.throw(_("From Date must be before To Date."))
    if (end - start).days > 92:
        frappe.throw(_("Select a date range of at most 93 days."))
    users = frappe.get_all("Has Role", filters={"role": "Support Team", "parenttype": "User"}, pluck="parent")
    members = frappe.get_all("User", filters={"name": ["in", users], "enabled": 1}, fields=["name", "full_name"]) if users else []
    if filters.get("user"):
        members = [user for user in members if user.name == filters.user]
    messages = frappe.get_all(
        "Job Message", filters={"creation": ["between", [str(start), str(add_days(end, 1))]]},
        fields=["name", "job", "sender", "sender_role", "creation"],
        order_by="creation asc, name asc", limit_page_length=0,
    )
    messages = [message for message in messages if getdate(message.creation) <= end]
    rows = response_rows(members, messages)
    columns = [
        {"fieldname": "user", "label": _("Support User"), "fieldtype": "Link", "options": "User", "width": 210},
        {"fieldname": "full_name", "label": _("Name"), "fieldtype": "Data", "width": 180},
        {"fieldname": "replies", "label": _("Replies"), "fieldtype": "Int", "width": 85},
    ]
    for key, label in [("average", "Average (min)"), ("minimum", "Fastest (min)"), ("maximum", "Slowest (min)")]:
        columns.append({"fieldname": key, "label": _(label), "fieldtype": "Float", "precision": 2, "width": 125})
    for hour in range(8, 20):
        columns.append({"fieldname": f"hour_{hour}", "label": f"{hour % 12 or 12}{'am' if hour < 12 else 'pm'}", "fieldtype": "Float", "precision": 2, "width": 85})
    return columns, rows, _("Minutes from the first unanswered technician message to the first Support reply, within the selected dates. Hour columns group by reply time in the site timezone. No reply is shown as blank; elapsed time includes nights and weekends.")


def response_rows(members, messages):
    samples = {user.name: [] for user in members}
    pending = {}
    for message in messages:
        timestamp = get_datetime(message.creation)
        if message.sender_role == "Technician":
            pending.setdefault(message.job, timestamp)
        elif message.sender_role == "Support" and message.job in pending:
            received = pending.pop(message.job)
            if message.sender in samples:
                samples[message.sender].append((timestamp.hour, max(0, (timestamp - received).total_seconds() / 60)))
    rows = []
    for user in members:
        values = samples[user.name]
        durations = [duration for hour, duration in values]
        row = {"user": user.name, "full_name": user.full_name, "replies": len(values)}
        if durations:
            row.update(average=sum(durations) / len(durations), minimum=min(durations), maximum=max(durations))
        for hour in range(8, 20):
            hourly = [duration for reply_hour, duration in values if reply_hour == hour]
            row[f"hour_{hour}"] = sum(hourly) / len(hourly) if hourly else None
        rows.append(row)
    return sorted(rows, key=lambda row: (row["full_name"] or row["user"]).lower())
