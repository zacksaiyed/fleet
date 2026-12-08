import frappe
from frappe.tests.utils import FrappeTestCase

from fleet.custom_py.completion_lock import assert_job_open, assert_task_open, validate_task


class TestCompletionLock(FrappeTestCase):
    def setUp(self):
        self.task = frappe.get_doc({"doctype": "Task", "name": "LOCK-" + frappe.generate_hash(length=10), "subject": "Lock test", "status": "Completed"})
        self.task.db_insert()
        self.addCleanup(frappe.db.rollback)

    def test_completed_task_blocks_jobs(self):
        with self.assertRaisesRegex(frappe.ValidationError, "Completed Task"):
            assert_task_open(self.task.name)
        job = frappe.get_doc({"doctype": "Job", "task": self.task.name})
        with self.assertRaisesRegex(frappe.ValidationError, "Completed Task"):
            job.before_insert()

    def test_completed_task_cannot_reopen(self):
        doc = frappe.get_doc("Task", self.task.name)
        doc.load_doc_before_save()
        doc.status = "Open"
        with self.assertRaisesRegex(frappe.ValidationError, "Completed Task"):
            validate_task(doc)

    def test_completed_job_and_completed_parent_are_locked(self):
        for status in ("Pending", "Completed"):
            job = frappe.get_doc({"doctype": "Job", "name": "LOCK-JOB-" + frappe.generate_hash(length=10), "task": self.task.name, "status": status})
            job.db_insert()
            with self.assertRaises(frappe.ValidationError):
                assert_job_open(job.name)
