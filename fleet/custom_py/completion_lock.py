import frappe
from frappe import _


def assert_task_open(task: str | None) -> None:
    if task and frappe.db.get_value("Task", task, "status") == "Completed":
        frappe.throw(_("Completed Task {0} is locked. Jobs cannot be added or changed.").format(task))


def assert_job_open(job: str) -> None:
    values = frappe.db.get_value("Job", job, ["status", "task"], as_dict=True)
    if not values:
        return
    if values.status == "Completed":
        frappe.throw(_("Completed Job {0} is locked and cannot be changed.").format(job))
    assert_task_open(values.task)


def validate_task(doc, method=None):
    before = doc.get_doc_before_save()
    if before and before.status == "Completed":
        frappe.throw(_("Completed Task {0} is locked and cannot be changed.").format(doc.name))
    old_rows = {row.job: row for row in (before.get("custom_task_jobs") or []) if row.job} if before else {}
    new_rows = {row.job: row for row in (doc.get("custom_task_jobs") or []) if row.job}
    for job, row in old_rows.items():
        if frappe.db.get_value("Job", job, "status") != "Completed":
            continue
        current = new_rows.get(job)
        if not current or any(current.get(field) != row.get(field) for field in ("vehicle", "task_type", "status")):
            frappe.throw(_("Completed Job {0} is locked and cannot be changed or removed.").format(job))
