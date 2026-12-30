import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import get_first_day

from fleet.custom_py.sim_activity import get_sim_activity_dates


class VehicleClassificationLog(Document):
    def validate(self):
        if not self.get("device_item"):
            frappe.throw(_("A Device Item is required for a classification log."))
        if not self.vehicle or not self.month:
            return
        self.month = get_first_day(self.month)
        customer = frappe.db.get_value("Vehicle", self.vehicle, "custom_customer")
        if self.customer and self.customer != customer:
            frappe.throw(_("Selected vehicle does not belong to this customer."))
        self.customer = customer
        dates = get_sim_activity_dates(self.vehicle, self.month, self.customer, include_future=True,
                                      item_group=self.get("item_group"), device_item=self.get("device_item"))
        self.local_last_activity_date = dates["Local"]
        self.cb_last_activity_date = dates["CB"]

    def on_update(self):
        if not self.get("device_item"):
            from fleet.custom_py.device_classification_logs import sync_device_logs

            sync_device_logs(self.vehicle, self.month)
