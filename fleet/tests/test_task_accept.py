import frappe
from frappe.tests.utils import FrappeTestCase

from fleet.mobile_api.tasks import respond_to_task
from fleet.v2.task_v2 import respond_to_task as respond_v2


class TestTaskAccept(FrappeTestCase):
    def setUp(self):
        previous_user = frappe.session.user
        frappe.set_user("Administrator")
        self.addCleanup(frappe.set_user, previous_user)
        self.addCleanup(frappe.db.rollback)
        key = frappe.generate_hash(length=10)
        self.user = "accept-test-" + key + "@example.com"
        frappe.get_doc({"doctype": "User", "name": self.user, "email": self.user,
                        "first_name": "Accept Test", "enabled": 1, "user_type": "System User"}).db_insert()
        frappe.get_doc({"doctype": "Has Role", "parent": self.user, "parenttype": "User",
                        "parentfield": "roles", "role": "Technician"}).db_insert()
        self.employee = "ACCEPT-EMP-" + key
        frappe.get_doc({"doctype": "Employee", "name": self.employee, "employee_name": "Accept Test",
                        "status": "Active", "designation": "Technician", "user_id": self.user}).db_insert()
        customer = "ACCEPT-CUSTOMER-" + key
        frappe.get_doc({"doctype": "Customer", "name": customer, "customer_name": "Accept Test"}).db_insert()
        self.task = "ACCEPT-TASK-" + key
        frappe.get_doc({"doctype": "Task", "name": self.task, "subject": "Accept test",
                        "status": "Open", "custom_customer": customer,
                        "custom_assign_to": self.employee}).db_insert()
        frappe.share.add("Task", self.task, user=self.user, read=1, notify=0)
        self.job = "ACCEPT-JOB-" + key
        frappe.get_doc({"doctype": "Job", "name": self.job, "title": "Accept test",
                        "task": self.task, "status": "Pending"}).db_insert()
        frappe.clear_cache(user=self.user)
        frappe.set_user(self.user)

    def assert_accept_without_warehouse(self, endpoint):
        sid = frappe.session.sid
        result = endpoint(task=self.task, action="accept")
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["task_status"], "Accepted")
        self.assertEqual(frappe.db.get_value("Task", self.task, "status"), "Accepted")
        self.assertEqual(frappe.db.get_value("Job", self.job, "completed_by_technician"), self.user)
        self.assertEqual(frappe.session.user, self.user)
        self.assertEqual(frappe.session.sid, sid)

    def test_mobile_accept_without_warehouse_preserves_session(self):
        self.assert_accept_without_warehouse(respond_to_task)

    def test_v2_accept_without_warehouse_preserves_session(self):
        self.assert_accept_without_warehouse(respond_v2)
