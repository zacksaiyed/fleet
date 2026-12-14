import frappe
from frappe.tests import IntegrationTestCase

from fleet.fleet.doctype.job.job import job_action


class TestJobCompletion(IntegrationTestCase):
    def setUp(self):
        self.previous_user = frappe.session.user
        frappe.set_user("Administrator")
        self.addCleanup(frappe.set_user, self.previous_user)
        self.addCleanup(frappe.db.rollback)
        self.gps = self.make_item("GPS Device")
        self.local_sim = self.make_item("SIM", "Local")
        self.iot_sim = self.make_item("SIM", "IOT")

    def make_item(self, item_type, sim_type=None):
        code = "TEST-COMPLETION-" + frappe.generate_hash(length=10)
        return frappe.get_doc({
            "doctype": "Item",
            "item_code": code,
            "item_name": code,
            "item_group": frappe.db.get_value("Item Group", {"is_group": 0}, "name"),
            "stock_uom": "Nos",
            "is_stock_item": 0,
            "custom_item_type": item_type,
            "custom_imei_no": code if item_type == "GPS Device" else None,
            "custom_serial_no": code if item_type == "SIM" else None,
            "custom_sensor_unique_number": code if item_type == "Fuel Sensor" else None,
            "custom_sim_type": sim_type,
        }).insert(ignore_permissions=True).name

    def make_job(self, items=(), task_type="Installation", vehicle=None):
        job = frappe.get_doc({
            "doctype": "Job",
            "name": "TEST-JOB-" + frappe.generate_hash(length=10),
            "title": "Completion validation test",
            "task_type": task_type,
            "status": "Pending",
            "vehicle_number": vehicle,
            "new_vehicle_number": "TEST-NEW-VEHICLE",
            "swap_make": "Test",
            "swap_model": "Test",
            "swap_type": "Local",
            "completion_comment": "Completed test",
            "job_images": [{"image": "/files/completion-test.png"}],
        })
        for item in items:
            if task_type == "Swap":
                job.append("items", {"items": item, "source": "Technician"})
            else:
                job.append("item_installed_removed", {"item": item, "installed_or_removed": "Installed"})
        return job

    def test_empty_jobs_cannot_complete_from_any_active_status(self):
        for status in ("Pending", "In Progress", "In Review"):
            job = self.make_job()
            job.status = status
            job.db_insert()
            with self.subTest(status=status), self.assertRaisesRegex(frappe.ValidationError, "at least one item"):
                job_action(job.name, "complete", comment="Completed")
            self.assertEqual(frappe.db.get_value("Job", job.name, "status"), status)

    def test_empty_removal_and_swap_jobs_are_rejected(self):
        for task_type in ("Removal", "Swap"):
            with self.subTest(task_type=task_type), self.assertRaisesRegex(frappe.ValidationError, "at least one item"):
                self.make_job(task_type=task_type)._validate_installation_job_requirements()

    def test_complete_action_accepts_all_three_source_statuses(self):
        for status in ("Pending", "In Progress", "In Review"):
            job = self.make_job([self.gps, self.local_sim])
            job.status = status
            job.db_insert()
            for row in job.item_installed_removed:
                row.db_insert()
            with self.subTest(status=status), self.assertRaisesRegex(frappe.ValidationError, "Completion comment is required"):
                job_action(job.name, "complete", comment="   ")
            self.assertEqual(frappe.db.get_value("Job", job.name, "status"), status)

    def test_on_hold_job_cannot_complete(self):
        job = self.make_job([self.gps, self.local_sim])
        job.status = "On Hold"
        job.db_insert()
        with self.assertRaisesRegex(frappe.ValidationError, "Pending, In Progress or In Review"):
            job_action(job.name, "complete", comment="Completed")

    def test_blank_item_rows_are_rejected(self):
        job = self.make_job([self.gps, self.local_sim])
        job.append("item_installed_removed", {})
        with self.assertRaisesRegex(frappe.ValidationError, "fill every item row"):
            job._validate_installation_job_requirements()

    def test_installation_cannot_hide_a_gps_in_removed_rows(self):
        job = self.make_job([self.gps, self.local_sim])
        job.item_installed_removed[0].installed_or_removed = "Removed"
        with self.assertRaisesRegex(frappe.ValidationError, "only contain Installed"):
            job._validate_installation_job_requirements()

    def test_non_gps_installation_does_not_require_a_sim(self):
        fuel_sensor = self.make_item("Fuel Sensor")
        self.make_job([fuel_sensor])._validate_installation_job_requirements()

    def test_gps_requires_a_sim_for_installation_and_swap(self):
        for task_type in ("Installation", "Swap", "Checkup", "Accessory", "Re-Installation"):
            with self.subTest(task_type=task_type), self.assertRaisesRegex(frappe.ValidationError, "At least one SIM"):
                self.make_job([self.gps], task_type)._validate_installation_job_requirements()

    def test_dashcam_requires_sim_and_accepts_local_or_iot(self):
        dashcam = self.make_item("DASHCAM")
        for task_type in ("Installation", "Swap", "Checkup", "Accessory", "Re-Installation"):
            with self.subTest(task_type=task_type), self.assertRaisesRegex(frappe.ValidationError, "At least one SIM"):
                self.make_job([dashcam], task_type)._validate_installation_job_requirements()
        for sim in (self.local_sim, self.iot_sim):
            self.make_job([dashcam, sim])._validate_installation_job_requirements()
        self.make_job([dashcam, self.local_sim, self.iot_sim])._validate_installation_job_requirements()
        with self.assertRaisesRegex(frappe.ValidationError, "require 2 SIMs"):
            self.make_job([dashcam, self.gps, self.local_sim])._validate_installation_job_requirements()
        self.make_job([dashcam, self.gps, self.local_sim, self.iot_sim])._validate_installation_job_requirements()
        another_local = self.make_item("SIM", "Local")
        self.make_job([dashcam, self.gps, self.local_sim, another_local])._validate_installation_job_requirements()
        with self.assertRaisesRegex(frappe.ValidationError, "Maximum 2 SIMs"):
            self.make_job([dashcam, self.gps, self.local_sim, self.iot_sim, another_local])._validate_installation_job_requirements()
        another_iot = self.make_item("SIM", "IOT")
        with self.assertRaisesRegex(frappe.ValidationError, "1 must be IOT"):
            self.make_job([dashcam, self.iot_sim, another_iot])._validate_installation_job_requirements()

    def test_one_local_or_iot_sim_is_allowed(self):
        for sim in (self.local_sim, self.iot_sim):
            self.make_job([self.gps, sim])._validate_installation_job_requirements()

    def test_two_sims_require_one_local_and_one_iot(self):
        self.make_job([self.gps, self.local_sim, self.iot_sim])._validate_installation_job_requirements()
        another_local = self.make_item("SIM", "Local")
        with self.assertRaisesRegex(frappe.ValidationError, "1 must be IOT"):
            self.make_job([self.gps, self.local_sim, another_local])._validate_installation_job_requirements()
        with self.assertRaisesRegex(frappe.ValidationError, "Maximum 2 SIMs"):
            self.make_job([self.gps, self.local_sim, self.iot_sim, another_local])._validate_installation_job_requirements()

    def test_duplicate_gps_and_duplicate_job_items_are_rejected(self):
        another_gps = self.make_item("GPS Device")
        with self.assertRaisesRegex(frappe.ValidationError, "Multiple GPS Devices"):
            self.make_job([self.gps, another_gps, self.local_sim])._validate_installation_job_requirements()
        with self.assertRaisesRegex(frappe.ValidationError, "multiple times"):
            self.make_job([self.gps, self.gps, self.local_sim])._validate_installation_job_requirements()

    def test_existing_sim_counts_but_removing_last_sim_is_rejected(self):
        vehicle = frappe.get_doc({
            "doctype": "Vehicle",
            "license_plate": "TESTGPS" + frappe.generate_hash(length=8).upper(),
            "make": "Test",
            "model": "Test",
            "last_odometer": 0,
            "fuel_type": "Petrol",
            "custom_vehicle_item": [{"item": self.local_sim, "item_type": "SIM", "status": "Installed"}],
        })
        vehicle.flags.updated_from_job_document = True
        vehicle.insert(ignore_permissions=True)
        job = self.make_job([self.gps], "Checkup", vehicle.name)
        job._validate_installation_job_requirements()
        job.append("item_installed_removed", {"item": self.local_sim, "installed_or_removed": "Removed"})
        with self.assertRaisesRegex(frappe.ValidationError, "At least one SIM"):
            job._validate_installation_job_requirements()
        job.append("item_installed_removed", {"item": self.iot_sim, "installed_or_removed": "Installed"})
        job._validate_installation_job_requirements()

    def test_item_master_type_cannot_be_overridden_to_hide_gps(self):
        job = self.make_job([self.gps])
        job.item_installed_removed[0].item_type = "SIM"
        with self.assertRaisesRegex(frappe.ValidationError, "At least one SIM"):
            job._validate_installation_job_requirements()

    def test_completion_requires_comment_but_images_are_optional(self):
        job = self.make_job([self.gps, self.local_sim])
        job.status = "Completed"
        job.completion_comment = "   "
        with self.assertRaisesRegex(frappe.ValidationError, "Completion comment"):
            job.validate()
        job.completion_comment = "Completed"
        job.job_images[0].image = ""
        job.validate()
        job.set("job_images", [])
        job.validate()
