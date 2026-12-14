import frappe
from frappe.tests.utils import FrappeTestCase

from fleet.fleet.report.crm_response_time.crm_response_time import response_rows


class TestCRMResponseTime(FrappeTestCase):
    def test_first_reply_uses_first_unanswered_message(self):
        members = [frappe._dict(name="support", full_name="Support")]
        messages = [
            self.message("Technician", "tech", "08:00:00"),
            self.message("Technician", "tech", "08:02:00"),
            self.message("Support", "support", "08:10:00"),
            self.message("Support", "support", "08:11:00"),
            self.message("Technician", "tech", "09:00:00"),
            self.message("Support", "support", "09:20:00"),
        ]
        row = response_rows(members, messages)[0]
        self.assertEqual(row["replies"], 2)
        self.assertEqual(row["average"], 15)
        self.assertEqual(row["hour_8"], 10)
        self.assertEqual(row["hour_9"], 20)

    def test_other_support_reply_closes_request(self):
        members = [frappe._dict(name="support", full_name="Support")]
        messages = [
            self.message("Technician", "tech", "08:00:00"),
            self.message("Support", "other", "08:10:00"),
            self.message("Support", "support", "08:11:00"),
        ]
        row = response_rows(members, messages)[0]
        self.assertEqual(row["replies"], 0)
        self.assertNotIn("average", row)

    @staticmethod
    def message(role, sender, time):
        return frappe._dict(job="job", sender=sender, sender_role=role, creation=f"2026-12-08 {time}")
