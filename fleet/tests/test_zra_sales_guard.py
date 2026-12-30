import frappe
from frappe.tests.utils import FrappeTestCase

from fleet.custom_py.zra_sales_guard import _guard_submit


class TestZRASalesGuard(FrappeTestCase):
    def setUp(self):
        super().setUp()
        self.addCleanup(frappe.db.rollback)
        self.company = "TEST-ZRA-GUARD-" + frappe.generate_hash(length=8)
        self.invoice = frappe._dict(company=self.company)
        self.calls = []

    def settings(self, active=1, enabled=1):
        if not frappe.db.exists("DocType", "ZRA SIS Settings"):
            self.skipTest("DigiTax settings are not installed")
        doc = frappe.get_doc({"doctype": "ZRA SIS Settings", "name": self.company,
            "company_name": self.company, "is_active": active,
            "sales_auto_submission_enabled": enabled})
        doc.db_insert()
        return doc

    def record(self, doc, method=None):
        self.calls.append(doc.company)
        return "called"

    def test_missing_settings_skip_legacy_hook(self):
        # A legacy handler would crash here if Fleet allowed it to run.
        def legacy(doc, method=None):
            settings = None
            return settings.get("sales_auto_submission_enabled")
        self.assertIsNone(_guard_submit(legacy)(self.invoice))

    def test_disabled_or_inactive_settings_skip(self):
        doc = self.settings(enabled=0)
        guarded = _guard_submit(self.record)
        self.assertIsNone(guarded(self.invoice))
        doc.db_set({"is_active": 0, "sales_auto_submission_enabled": 1})
        self.assertIsNone(guarded(self.invoice))
        self.assertEqual(self.calls, [])

    def test_active_settings_delegate_and_other_company_skips(self):
        self.settings()
        guarded = _guard_submit(self.record)
        self.assertEqual(guarded(self.invoice), "called")
        self.assertIsNone(guarded(frappe._dict(company="UNCONFIGURED-COMPANY")))
        self.assertEqual(self.calls, [self.company])

    def test_per_invoice_opt_out_skips(self):
        self.settings()
        self.invoice.custom_prevent_sis_submission = 1
        self.assertIsNone(_guard_submit(self.record)(self.invoice))
        self.assertEqual(self.calls, [])

    def test_errors_for_enabled_integration_are_not_hidden(self):
        self.settings()
        def broken(doc, method=None):
            raise frappe.ValidationError("Enabled integration failure")
        with self.assertRaisesRegex(frappe.ValidationError, "Enabled integration failure"):
            _guard_submit(broken)(self.invoice)

    def test_installed_digitax_handler_is_redirected_once(self):
        from copy import deepcopy
        from fleet.custom_py.zra_sales_guard import APP, HOOK_MODULE, prepare_sales_submit

        if APP not in frappe.get_installed_apps():
            self.skipTest("DigiTax is not installed")
        original = deepcopy(frappe.get_doc_hooks())
        dispatch = "fleet.custom_py.zra_sales_guard.on_sales_submit"
        try:
            prepare_sales_submit(self.invoice)
            handlers = frappe.get_doc_hooks()["Sales Invoice"]["on_submit"]
            self.assertIn(dispatch, handlers)
            self.assertNotIn(f"{HOOK_MODULE}.on_submit", handlers)
            self.assertIsNone(frappe.get_attr(dispatch)(self.invoice))
            prepare_sales_submit(self.invoice)
            self.assertEqual(frappe.get_doc_hooks()["Sales Invoice"]["on_submit"].count(dispatch), 1)
        finally:
            frappe.local.doc_events_hooks = original
