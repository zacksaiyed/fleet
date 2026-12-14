import frappe
from frappe.tests.utils import FrappeTestCase

from fleet.patches.rename_customers_to_ttz_series import apply_renames, get_rename_plan


class TestCustomerNameRename(FrappeTestCase):
    def setUp(self):
        previous_user = frappe.session.user
        frappe.set_user("Administrator")
        self.addCleanup(frappe.set_user, previous_user)
        self.addCleanup(frappe.db.rollback)
        self.key = "TEST-RENAME-" + frappe.generate_hash(length=8)

    def make_customer(self, suffix, display_name):
        doc = frappe.get_doc({"doctype": "Customer", "name": self.key + suffix,
                              "customer_name": display_name})
        doc.db_insert()
        return doc

    def test_rename_updates_links_and_second_run_is_empty(self):
        customer = self.make_customer("-OLD", "Parent & Name")
        vehicle = frappe.get_doc({"doctype": "Vehicle", "name": self.key + "-VEHICLE",
                                  "custom_customer": customer.name})
        vehicle.db_insert()
        child = self.make_customer("-CHILD", "Child")
        frappe.db.set_value("Customer", child.name, "custom_parent_customer", customer.name)
        child.reload()
        plan = get_rename_plan([customer, child])
        parent_target, child_target = plan[0][1], plan[1][1]
        self.assertRegex(parent_target, r"^TTZ-\d{5,}$")
        self.assertRegex(child_target, r"^TTZ-ParentName-\d{5,}$")
        self.assertNotEqual(parent_target.split("-")[-1], child_target.split("-")[-1])
        apply_renames(plan)
        self.assertEqual(frappe.db.get_value("Vehicle", vehicle.name, "custom_customer"), parent_target)
        self.assertEqual(frappe.db.get_value("Customer", child_target, "custom_parent_customer"), parent_target)
        self.assertEqual(get_rename_plan([frappe.get_doc("Customer", parent_target),
                                         frappe.get_doc("Customer", child_target)]), [])

    def test_creation_uses_same_rule_and_shared_counter(self):
        from fleet.custom_py.customer_custom import autoname_customer
        parent = self.make_customer("-PARENT", "A & B")
        doc = frappe.get_doc({"doctype": "Customer", "custom_parent_customer": parent.name})
        autoname_customer(doc)
        self.assertRegex(doc.name, r"^TTZ-AB-\d{5,}$")
        serial = int(doc.name.split("-")[-1])
        doc.custom_is_group = 1
        autoname_customer(doc)
        self.assertEqual(doc.name, f"TTZ-{serial + 1:05d}")
