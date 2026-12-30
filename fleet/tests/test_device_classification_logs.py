import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import getdate

from fleet.custom_py.device_classification_logs import sync_device_logs


class TestDeviceClassificationLogs(IntegrationTestCase):
    def setUp(self):
        super().setUp()
        frappe.set_user('Administrator')
        self.key = 'DEVICE-LOG-' + frappe.generate_hash(length=8)
        frappe.get_doc({'doctype': 'Customer', 'name': self.key, 'customer_name': self.key}).db_insert()
        frappe.get_doc({'doctype': 'Vehicle', 'name': self.key, 'custom_customer': self.key}).db_insert()
        for group in ('GPS Device', 'DASHCAM'):
            if not frappe.db.exists('Item Group', group):
                frappe.get_doc({'doctype': 'Item Group', 'name': group, 'item_group_name': group,
                                'is_group': 0, 'custom_is_subscription': 1}).db_insert()
            else:
                frappe.db.set_value('Item Group', group, 'custom_is_subscription', 1)
        self.local = self.item('LOCAL', 'SIM', custom_sim_type='Local')
        self.iot = self.item('IOT', 'SIM', custom_sim_type='IOT', custom_linked_device='DASHCAM')
        self.gps = self.item('GPS', 'GPS Device')
        self.dash = self.item('DASH', 'DASHCAM', installed='2026-12-30')

    def item(self, suffix, group, installed='2026-12-01', **fields):
        code = self.key + suffix
        frappe.get_doc({'doctype': 'Item', 'name': code, 'item_code': code, 'item_name': code,
                        'item_group': group, 'custom_item_type': group, **fields}).db_insert()
        frappe.get_doc({'doctype': 'Vehicle Item', 'parent': self.key, 'parenttype': 'Vehicle',
                        'parentfield': 'custom_vehicle_item', 'item': code, 'item_type': group,
                        'status': 'Installed', 'date_of_installation': installed}).db_insert()
        return code

    def test_devices_have_separate_logs_and_idempotent_history(self):
        for _ in range(2):
            sync_device_logs(self.key, '2026-12-01')
        logs = frappe.get_all('Vehicle Classification Log', filters={'vehicle': self.key},
                              fields=['device_item', 'classification_type', 'local_days', 'cb_days'])
        self.assertEqual(len(logs), 2)
        by_item = {row.device_item: row for row in logs}
        self.assertEqual(by_item[self.gps].classification_type, 'Local')
        self.assertEqual(by_item[self.dash].classification_type, 'CB')
        self.assertEqual(by_item[self.dash].cb_days, 2)
        histories = frappe.get_all('Vehicle Classification History', filters={'vehicle': self.key},
                                   fields=['device_item', 'item'])
        self.assertEqual(len(histories), 2)
        self.assertFalse(any(row.device_item == self.gps and row.item == self.iot for row in histories))
        self.assertFalse(any(row.device_item == self.dash and row.item == self.local for row in histories))

    def test_activity_dates_do_not_leak_between_devices(self):
        frappe.get_doc({'doctype': 'Vehicle Activity Details', 'customer': self.key,
                        'vehicle': self.key, 'item': self.local, 'gps_item': self.gps,
                        'last_activity_date': '2026-12-20'}).db_insert()
        sync_device_logs(self.key, '2026-12-01')
        gps = frappe.db.get_value('Vehicle Classification Log', {'device_item': self.gps}, 'local_last_activity_date')
        dash = frappe.db.get_value('Vehicle Classification Log', {'device_item': self.dash}, 'local_last_activity_date')
        self.assertEqual(getdate(gps), getdate('2026-12-20'))
        self.assertIsNone(dash)

    def test_future_subscription_group_gets_own_activity_and_history(self):
        group = self.key + '-SENSOR'
        frappe.get_doc({'doctype': 'Item Group', 'name': group, 'item_group_name': group,
                        'is_group': 0, 'custom_is_subscription': 1}).db_insert()
        device = self.item('SENSOR', group)
        from fleet.custom_py.gps_activity_import import resolve_activity_sim

        self.assertEqual(resolve_activity_sim(self.key, device, '2026-12-20'), self.local)
        sync_device_logs(self.key, '2026-12-01')
        log = frappe.db.get_value('Vehicle Classification Log', {'device_item': device},
                                  ['item_group', 'classification_type'], as_dict=True)
        self.assertEqual(log.item_group, group)
        self.assertEqual(log.classification_type, 'Local')

    def test_sim_removal_is_recorded_per_affected_device(self):
        frappe.db.set_value('Vehicle Item', {'parent': self.key, 'item': self.iot},
                            {'status': 'Removed', 'date_of_removal': '2026-12-30'})
        sync_device_logs(self.key, '2026-12-01')
        history = frappe.get_all('Vehicle Classification History', filters={
            'vehicle': self.key, 'item': self.iot, 'event_type': 'Removed'}, fields=['device_item'])
        self.assertEqual([row.device_item for row in history], [self.dash])
        fallback = frappe.get_all('Vehicle Classification History', filters={
            'device_item': self.dash, 'item': self.local, 'event_type': 'Installed'}, fields=['effective_date'])
        self.assertEqual([getdate(row.effective_date) for row in fallback], [getdate('2026-12-31')])

    def test_linked_iot_removes_obsolete_local_history_without_changing_gps(self):
        stale = frappe.get_doc({'doctype': 'Vehicle Classification History', 'vehicle': self.key,
                                'customer': self.key, 'device_item': self.dash, 'item_group': 'DASHCAM',
                                'item': self.local, 'event_type': 'Installed',
                                'effective_date': '2026-12-30', 'vehicle_classification': 'Local'})
        stale.db_insert()
        sync_device_logs(self.key, '2026-12-01')
        self.assertFalse(frappe.db.exists('Vehicle Classification History', stale.name))
        history = frappe.get_all('Vehicle Classification History', filters={'vehicle': self.key},
                                 fields=['device_item', 'item', 'vehicle_classification'])
        self.assertEqual(len(history), 2)
        self.assertTrue(any(row.device_item == self.gps and row.item == self.local for row in history))
        self.assertTrue(any(row.device_item == self.dash and row.item == self.iot for row in history))

    def test_legacy_shared_sim_activity_does_not_skip_a_device_upload(self):
        from fleet.custom_py.gps_activity_import import find_saved_activity

        frappe.db.delete('Vehicle Item', {'parent': self.key, 'item': self.iot})
        frappe.get_doc({'doctype': 'Vehicle Activity Details', 'customer': self.key,
                        'vehicle': self.key, 'item': self.local,
                        'last_activity_date': '2026-12-31'}).db_insert()
        self.assertIsNone(find_saved_activity({'customer': self.key, 'vehicle': self.key,
                                              'item': self.local, 'gps_item': self.dash,
                                              'last_activity_date': '2026-12-31'}))

    def test_migration_maps_only_unambiguous_legacy_activity(self):
        from fleet.patches.add_device_classification_logs import _map_unambiguous_activities

        row = frappe.get_doc({'doctype': 'Vehicle Activity Details', 'customer': self.key,
                              'vehicle': self.key, 'item': self.local,
                              'last_activity_date': '2026-12-20'})
        row.db_insert()
        _map_unambiguous_activities()
        row.reload()
        self.assertEqual(row.gps_item, self.gps)
        self.assertEqual(row.item_group, 'GPS Device')

    def test_scheduler_replaces_combined_log_with_exactly_two_device_logs(self):
        from fleet.custom_py.classification_scheduler import sync_single_vehicle_classification_log

        frappe.get_doc({'doctype': 'Vehicle Classification Log', 'vehicle': self.key,
                        'customer': self.key, 'month': '2026-12-01',
                        'classification_type': 'CB'}).db_insert()
        for _ in range(2):
            sync_single_vehicle_classification_log(self.key, '2026-12-01')
        logs = frappe.get_all('Vehicle Classification Log', filters={'vehicle': self.key},
                              fields=['device_item'])
        self.assertEqual({row.device_item for row in logs}, {self.gps, self.dash})
        self.assertEqual(len(logs), 2)

    def test_unsaved_month_classification_counts_only_device_installed_days(self):
        from fleet.custom_py.device_sim import get_device_classification

        self.assertEqual(get_device_classification(self.key, 'DASHCAM', '2026-12-01'), 'CB')
        self.assertEqual(get_device_classification(self.key, 'GPS Device', '2026-12-01'), 'LOCAL')
        self.assertFalse(frappe.db.exists('Vehicle Classification Log', {'vehicle': self.key}))

    def test_dashcam_invoice_table_uses_cb_and_its_own_installation_date(self):
        import json
        from fleet.custom_py.billing import _build_fleet_json_structures

        invoice = frappe.get_doc({'doctype': 'Sales Invoice', 'items': [{
            'item_code': self.dash, 'rate': 0, 'qty': 1, 'custom_vehicle': self.key,
            'custom_registration_number': self.key, 'custom_vehicle_type': 'CB',
        }]})
        _build_fleet_json_structures(invoice, '2026-11-01')
        self.assertEqual(json.loads(invoice.custom_fleet_data_json), [])
        rows = json.loads(invoice.custom_cb_fleet_data_json)
        self.assertEqual(rows[0]['device_number'], self.dash)
        self.assertEqual(rows[0]['date_of_installation'], '2026-12-30')
