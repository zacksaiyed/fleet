import frappe
from frappe.tests import IntegrationTestCase

from fleet.custom_py.billing import _configured_component_exchange_rate


class TestZMWComponentExchange(IntegrationTestCase):
    def test_direct_inverse_and_missing_rate(self):
        for source, target in [("ZMW", "ZAR"), ("ZAR", "ZMW")]:
            frappe.db.delete("Currency Exchange", {"from_currency": source, "to_currency": target})
        with self.assertRaisesRegex(frappe.ValidationError, "Set a Currency Exchange"):
            _configured_component_exchange_rate("ZMW", "ZAR", "2026-12-08")
        doc = frappe.get_doc({"doctype": "Currency Exchange", "date": "2026-12-08", "from_currency": "ZMW", "to_currency": "ZAR", "exchange_rate": 0.7})
        doc.insert(ignore_permissions=True)
        self.assertAlmostEqual(_configured_component_exchange_rate("ZMW", "ZAR", "2026-12-08"), 0.7)
        self.assertAlmostEqual(_configured_component_exchange_rate("ZAR", "ZMW", "2026-12-08"), 1 / 0.7)
        with self.assertRaises(frappe.ValidationError):
            _configured_component_exchange_rate("ZMW", "ZAR", "2026-12-07")
