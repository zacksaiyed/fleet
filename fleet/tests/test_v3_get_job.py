import frappe
from frappe.tests import IntegrationTestCase

from fleet.v2.task_v2 import get_job as get_v2_job
from fleet.v3.inventory_v3 import get_job


class TestV3GetJob(IntegrationTestCase):
    def setUp(self):
        super().setUp()
        self.addCleanup(frappe.set_user, frappe.session.user)
        self.addCleanup(frappe.db.rollback)
        frappe.set_user('Administrator')
        self.prefix = 'TEST-V3-JOB-' + frappe.generate_hash(length=8)
        self.user = self.prefix.lower() + '@example.com'
        self.employee = self.prefix + '-EMP'
        self.insert('User', self.user, email=self.user, enabled=1, user_type='System User')
        self.insert('Employee', self.employee, user_id=self.user)
        self.items = {}
        for suffix, sim_type, linked in [('LOCAL', 'Local', 'DASHCAM'), ('GPS', 'IOT', 'GPS Device'),
                                         ('DASHCAM', 'IOT', 'DASHCAM'), ('UNLINKED', 'IOT', None),
                                         ('UNKNOWN', None, None)]:
            code = self.prefix + '-' + suffix
            self.insert('Item', code, item_code=code, item_name=code, item_group='SIM',
                        custom_item_type='SIM', custom_sim_type=sim_type, custom_linked_device=linked)
            self.items[suffix] = code
        device = self.prefix + '-DEVICE'
        self.insert('Item', device, item_code=device, item_name=device, item_group='GPS Device',
                    custom_item_type='GPS Device')
        self.items['DEVICE'] = device
        frappe.set_user(self.user)

    def test_response_matches_existing_contract_for_all_job_types(self):
        from fleet.v3.job_details import enrich_job_items

        for kind in ['Installation', 'Checkup', 'Removal', 'Accessory', 'Re-Installation', 'Swap']:
            with self.subTest(kind=kind):
                job = self.make_job(kind)
                expected = get_v2_job(job)
                enrich_job_items(expected['job'])
                self.assert_existing_fields(get_job(job), expected)

    def test_type_specific_fields_follow_item_metadata(self):
        from fleet.v3.item_fields import get_type_fields

        fields = get_type_fields({'GPS Device', 'SIM', 'Fuel Sensor', 'DASHCAM'})
        self.assertIn('custom_imei_no', fields['GPS Device'])
        self.assertIn('custom_sim_type', fields['SIM'])
        self.assertIn('custom_sensor_unique_number', fields['Fuel Sensor'])
        self.assertIn('custom_mac_id', fields['Fuel Sensor'])
        self.assertIn('custom_dashcam_unique_number', fields['DASHCAM'])
        self.assertNotIn('custom_default_billing_price', fields['SIM'])
        job = self.make_job('Installation')
        code = self.prefix + '-FUEL'
        self.insert('Item', code, item_code=code, item_name=code, item_group='Fuel Sensor',
                    custom_item_type='Fuel Sensor', custom_sensor_unique_number='SENSOR-123', custom_mac_id='MAC-123')
        self.insert('Job Item', code, parent=job, parenttype='Job', parentfield='item_installed_removed',
                    item=code, item_type='Fuel Sensor', installed_or_removed='Installed')
        groups = {g['item_type']: g for g in get_job(job)['job']['item_installed_removed']}
        row = groups['Fuel Sensor']['items'][0]
        self.assertEqual(row['custom_sensor_unique_number'], 'SENSOR-123')
        self.assertEqual(row['custom_mac_id'], 'MAC-123')

    def assert_existing_fields(self, actual, expected):
        if isinstance(expected, dict):
            for key, value in expected.items():
                self.assertIn(key, actual)
                self.assert_existing_fields(actual[key], value)
        elif isinstance(expected, list):
            self.assertEqual(len(actual), len(expected))
            for actual_row, expected_row in zip(actual, expected):
                self.assert_existing_fields(actual_row, expected_row)
        else:
            self.assertEqual(actual, expected)

    def test_groups_sim_items_for_each_job_type_and_preserves_v2(self):
        for kind in ['Installation', 'Removal', 'Accessory', 'Re-Installation', 'Swap']:
            with self.subTest(kind=kind):
                job = self.make_job(kind)
                result = get_job(job)
                self.assertEqual(result['status'], 'success')
                details = result['job']
                groups = {g['item_type']: g for g in details['item_installed_removed']}
                self.assertEqual(groups['GPS Device']['items'][0]['item_code'], self.items['DEVICE'])
                self.assertNotIn('custom_sim_type', groups['GPS Device']['items'][0])
                self.assertEqual(groups['SIM Local']['total_qty'], 1)
                self.assertIsNone(groups['SIM Local']['items'][0]['custom_linked_device'])
                self.assertEqual(groups['SIM IOT']['total_qty'], 3)
                subgroups = {g['item_type']: g for g in groups['SIM IOT']['groups']}
                self.assertEqual(set(subgroups), {'SIM IOT GPS Device', 'SIM IOT DASHCAM', 'SIM IOT (Unlinked)'})
                row = subgroups['SIM IOT DASHCAM']['items'][0]
                self.assertEqual(row['custom_sim_type'], 'IOT')
                self.assertEqual(row['custom_linked_device'], 'DASHCAM')
                self.assertIn('installed_or_removed', row)
                self.assertIn('destination', row)
                self.assertEqual(groups['SIM (Unspecified)']['total_qty'], 1)
                self.assertIn('SIM', {g['item_type'] for g in get_v2_job(job)['job']['item_installed_removed']})

    def test_checkup_replacement_metadata_identifies_both_sims(self):
        job = self.make_job('Checkup')
        frappe.db.set_value('Job Item', self.prefix + '-Checkup-DASHCAM', 'replace_against', self.items['LOCAL'])
        result = get_job(job)['job']
        self.assertEqual(result['item_installed_removed'], [])
        row = result['replaced_items'][0]
        self.assertEqual(row['old_asset_details']['custom_sim_type'], 'Local')
        self.assertIsNone(row['old_asset_details']['custom_linked_device'])
        self.assertEqual(row['new_asset_details']['inventory_group'], 'SIM IOT DASHCAM')

    def test_removal_and_swap_rows_include_metadata(self):
        for kind, doctype, field, section in [('Removal', 'Removal Items', 'item', 'removal_items'),
                                               ('Swap', 'Swap Items', 'items', 'swap_items')]:
            job = self.make_job(kind)
            self.insert(doctype, self.prefix + '-' + doctype, parent=job, parenttype='Job',
                        parentfield=section, item_type='SIM', **{field: self.items['GPS']})
            row = get_job(job)['job'][section][0]
            self.assertEqual(row['custom_sim_type'], 'IOT')
            self.assertEqual(row['custom_linked_device'], 'GPS Device')

    def test_old_assets_include_sim_classification(self):
        job = self.make_job('Checkup')
        vehicle = (self.prefix + '-VEH').upper()
        self.insert('Vehicle', vehicle, license_plate=vehicle)
        frappe.db.set_value('Job', job, 'vehicle_number', vehicle)
        code = self.prefix + '-OLD'
        self.insert('Item', code, item_code=code, item_group='SIM', custom_item_type='SIM', custom_sim_type='Local')
        self.insert('Vehicle Item', code, parent=vehicle, parenttype='Vehicle', parentfield='items',
                    item=code, item_type='SIM', status='Installed')
        row = get_job(job)['job']['old_asset'][0]
        self.assertEqual(row['inventory_group'], 'SIM Local')

    def test_unassigned_missing_and_guest_requests_return_no_job(self):
        job = self.make_job('Installation')
        frappe.db.set_value('Job', job, 'assigned_technician', 'OTHER-EMPLOYEE')
        for name in [job, self.prefix + '-MISSING']:
            result = get_job(name)
            self.assertEqual(result['code'], 'NOT_FOUND')
            self.assertNotIn('job', result)
        frappe.set_user('Guest')
        self.assertEqual(get_job(job)['code'], 'SESSION_EXPIRED')

    def make_job(self, kind):
        name = self.prefix + '-' + kind
        self.insert('Job', name, assigned_technician=self.employee, task_type=kind, status='Pending')
        for suffix, code in self.items.items():
            self.insert('Job Item', name + '-' + suffix, parent=name, parenttype='Job',
                        parentfield='item_installed_removed', item=code,
                        item_type='GPS Device' if suffix == 'DEVICE' else 'SIM',
                        item_name=code, installed_or_removed='Installed')
        return name

    def insert(self, doctype, name, **fields):
        frappe.get_doc({'doctype': doctype, 'name': name, **fields}).db_insert()
