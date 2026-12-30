import re

import frappe
from frappe.model.document import Document
from frappe.query_builder.functions import Max
from frappe.utils import add_to_date, flt, get_datetime, getdate, now, now_datetime, nowdate

from fleet.custom_py import accessory_units
from fleet.custom_py.accessory_units import stock_fields, unit_key, vehicle_fields

# _VEH_RE = re.compile(r"^[A-Z]{3}\d{3,4}$")
GPS_ITEM_TYPE = "GPS Device"


class Job(Document):

	def before_insert(self):
		from fleet.custom_py.completion_lock import assert_task_open

		assert_task_open(self.task)
		if not getattr(self, "creation_date", None):
			self.creation_date = self.date or (getdate(self.creation) if getattr(self, "creation", None) else frappe.utils.today())
		if self.task_type in ["Installation", "Accessory", "Swap"]:
			self.is_chargeable = 1
		elif self.task_type == "Removal":
			self.is_chargeable = 0
		elif (getattr(self, "status", None) in ["In Progress", "Pending"] or not getattr(self, "status", None)) and self.task_type not in ["Removal", "Re-Installation"]:
			self.is_chargeable = 1

	def before_save(self):
		if not getattr(self, "creation_date", None):
			self.creation_date = self.date or (getdate(self.creation) if getattr(self, "creation", None) else frappe.utils.today())

		if self.status == "In Review" and not getattr(self, "in_review_date", None):
			self.in_review_date = (
				getdate(self.completed_on_technician)
				if getattr(self, "completed_on_technician", None)
				else frappe.utils.today()
			)

		if self.status == "Completed" and not getattr(self, "complete_date", None):
			self.complete_date = (
				getdate(self.completed_on_support)
				if getattr(self, "completed_on_support", None)
				else frappe.utils.today()
			)

		if self.task_type in ["Installation", "Accessory", "Swap"]:
			self.is_chargeable = 1
		elif self.task_type == "Removal":
			self.is_chargeable = 0
			self.chargeable_reason = None
			self.chargeable_reason_description = None

		if self.item_installed_removed:
			for row in self.item_installed_removed:
				if self.task_type == "Removal" or getattr(row, "installed_or_removed", "Installed") == "Removed":
					row.is_chargeable = 0
					row.chargeable_reason = None
					row.chargeable_reason_description = None
				elif self.task_type in ["Installation", "Accessory"]:
					if getattr(row, "installed_or_removed", "Installed") == "Installed":
						row.is_chargeable = 1
				elif getattr(row, "installed_or_removed", "Installed") == "Installed":
					if not hasattr(row, "is_chargeable") or row.is_chargeable is None:
						row.is_chargeable = 1 if self.task_type == "Swap" else 0
					if not row.is_chargeable:
						row.chargeable_reason = None
						row.chargeable_reason_description = None

		self._vehicle_strip()
		self._fetch_technician_warehouse()
		self._fetch_customer_warehouse()
		self._set_date_from_task()
		self._set_vehicle_number()
		self._fetch_vehicle_details()
		accessory_units.validate_job(self)

		if self.item_installed_removed:
			for row in self.item_installed_removed:
				if self.task_type != "Checkup" or row.installed_or_removed != "Installed":
					row.replace_against = None
				if row.installed_or_removed == "Removed":
					row.replace_against = None
					row.is_chargeable = 0
					row.chargeable_reason = None
					row.chargeable_reason_description = None

				if row.item:
					item_data = frappe.db.get_value("Item", row.item, ["custom_mac_id", "custom_mobile_number", "custom_item_type"], as_dict=True)
					if item_data:
						type_val = str(item_data.get("custom_item_type") or row.get("item_type") or "").strip().upper()
						if type_val == "SIM":
							row.custom_device_id = item_data.get("custom_mobile_number")
						else:
							row.custom_device_id = item_data.get("custom_mac_id")

		# if self.status == "Pending" and self.item_installed_removed:
		# 	self.status = "In Progress"
		if self.status == "Pending" and self.item_installed_removed and self.task_type != "Swap":
			self.status = "In Progress"
		elif self.status == "Pending" and self.items and self.task_type == "Swap":
			self.status = "In Progress"

		if self.status in ["In Progress", "Pending"] and self.task_type not in ["Removal", "Re-Installation"]:
			self.is_chargeable = 1

	def validate(self):
		from fleet.custom_py.completion_lock import assert_task_open

		assert_task_open(self.task)
		before = self.get_doc_before_save()
		if before:
			assert_task_open(before.task)
		if before and before.get("status") in ("Completed", "Cancelled"):
			frappe.throw(
				f"This job is <b>{before.get('status')}</b> and cannot be modified.",
				title="Job Locked"
			)

		if before and before.get("status") == "In Review":
			allowed = {"Support Team", "Fleet Administrator", "Fleet Manager",
			           "Administrator", "System Manager"}
			if not allowed & set(frappe.get_roles()):
				frappe.throw(
					"This job is <b>In Review</b> and can only be edited by support staff.",
					title="Job Locked"
				)

		if self.vehicle_number:
			self.vehicle_number = self.vehicle_number.replace(" ", "").upper()
		if self.task_type == "Swap":
			if self.new_vehicle_number:
				self.new_vehicle_number = self.new_vehicle_number.replace(" ", "").upper()

			# if not _VEH_RE.match(self.vehicle_number):
			# 	frappe.throw(
			# 		"Vehicle Number must be in the format <b>ABC123</b> or <b>ABC1234</b> "
			# 		"(3 letters followed by 3 or 4 digits).",
			# 		title="Invalid Vehicle Number"
			# 	)

		self._validate_vehicle_existence()
		self.validate_swap_vehicle()

		if self.status == "Completed":
			if before and before.status not in ("Pending", "In Progress", "In Review"):
				frappe.throw(frappe._("Job must be Pending, In Progress or In Review to complete."))
			if not (self.completion_comment or "").strip():
				frappe.throw("Completion comment is mandatory before marking a Job as Completed.")
			self._validate_installation_job_requirements()

	def _validate_installation_job_requirements(self):
		task_type = (getattr(self, "task_type", None) or "").strip()
		item_field = "items" if task_type == "Swap" else "item_installed_removed"
		code_field = "items" if task_type == "Swap" else "item"
		rows = self.get(item_field) or []
		if not rows or any(not row.get(code_field) for row in rows):
			frappe.throw(
				frappe._("Add at least one item and fill every item row before completing the job."),
				title=frappe._("Missing Items"),
			)
		if task_type != "Swap":
			for row in rows:
				if row.installed_or_removed not in ("Installed", "Removed"):
					frappe.throw(frappe._("Select Installed or Removed for every item row before completing the job."))
				if task_type == "Installation" and row.installed_or_removed != "Installed":
					frappe.throw(frappe._("Installation jobs can only contain Installed items."))
				if task_type == "Removal" and row.installed_or_removed != "Removed":
					frappe.throw(frappe._("Removal jobs can only contain Removed items."))
		if task_type not in ("Installation", "Checkup", "Accessory", "Re-Installation", "Swap"):
			return

		if task_type == "Swap":
			if not (self.new_vehicle_number or "").strip():
				frappe.throw(frappe._("New Vehicle Number is mandatory for Swap job."), title=frappe._("Missing New Vehicle"))
			if not self.swap_type:
				frappe.throw(frappe._("New Vehicle Type is mandatory for Swap job."), title=frappe._("Missing New Vehicle Details"))
			if not (self.swap_make or "").strip():
				frappe.throw(frappe._("New Vehicle Make is mandatory for Swap job."), title=frappe._("Missing New Vehicle Details"))
			if not (self.swap_model or "").strip():
				frappe.throw(frappe._("New Vehicle Model is mandatory for Swap job."), title=frappe._("Missing New Vehicle Details"))

			# Prevent duplicate items in Swap items
			swap_items = [unit_key(r, "items") for r in (self.get("items") or []) if r.items]
			if not swap_items:
				frappe.throw(frappe._("At least one item must be installed on the new vehicle in a Swap job."), title=frappe._("Missing Items"))

			seen_swap_items = set()
			for key in swap_items:
				if key in seen_swap_items:
					frappe.throw(
						frappe._("Cannot complete Swap job: Item {0} is added multiple times to the new vehicle.").format(key[1] or key[0]),
						title=frappe._("Duplicate Item")
					)
				seen_swap_items.add(key)

			final_installed = {code for code, serial in swap_items}
			row_type_map = {r.items: r.item_type for r in (self.get("items") or []) if r.items and r.get("item_type")}
		else:
			# 1. Prevent duplicate items in current job's Installed rows
			installed_rows = [
				row for row in (self.get("item_installed_removed") or [])
				if row.item and getattr(row, "installed_or_removed", "Installed") == "Installed"
			]
			seen_job_items = set()
			for row in installed_rows:
				if unit_key(row) in seen_job_items:
					frappe.throw(
						frappe._("Cannot complete {0} job: Item {1} is added multiple times as Installed in this job.").format(task_type, row.item),
						title=frappe._("Duplicate Item")
					)
				seen_job_items.add(unit_key(row))

			# 2. Compute final installed items on vehicle
			final_installed = set()

			# For existing vehicles, start with currently Installed items on the vehicle
			if self.vehicle_number and frappe.db.exists("Vehicle", self.vehicle_number):
				v_items = frappe.db.get_all(
					"Vehicle Item",
					filters={"parent": self.vehicle_number, "status": "Installed"},
					pluck="item"
				)
				for item_code in v_items:
					if item_code:
						final_installed.add(item_code)

			# Apply current job's removals and installations
			row_type_map = {}
			for row in (self.get("item_installed_removed") or []):
				if not row.item:
					continue
				if row.get("item_type"):
					row_type_map[row.item] = row.item_type
				inst_rem = getattr(row, "installed_or_removed", "Installed")
				if inst_rem == "Removed":
					final_installed.discard(row.item)
				elif inst_rem == "Installed":
					final_installed.add(row.item)

		# 3. Categorize items by type
		items_by_type = {}
		for item_code in final_installed:
			item_data = frappe.db.get_value(
				"Item",
				item_code,
				["custom_item_type", "custom_sim_type"],
				as_dict=True
			) or {}

			raw_type = (item_data.get("custom_item_type") or row_type_map.get(item_code) or "").strip()
			if not raw_type:
				raw_type = (frappe.db.get_value("Vehicle Item", {"item": item_code}, "item_type") or "").strip()

			sim_type = (item_data.get("custom_sim_type") or "").strip().upper()

			raw_upper = raw_type.upper()
			if "GPS" in raw_upper:
				norm_type = "GPS Device"
			elif "SIM" in raw_upper:
				norm_type = "SIM"
			elif "DASH" in raw_upper or "CAM" in raw_upper:
				norm_type = "DASHCAM"
			elif "FUEL" in raw_upper:
				norm_type = "Fuel Sensor"
			elif "TEMP" in raw_upper:
				norm_type = "Temperature"
			else:
				norm_type = raw_type.title() if raw_type else "Accessory"

			items_by_type.setdefault(norm_type, []).append({
				"item": item_code,
				"sim_type": sim_type,
				"raw_type": raw_type
			})

		# 4. GPS validation
		gps_items = items_by_type.get("GPS Device", [])
		if len(gps_items) > 1:
			item_list = ", ".join(x["item"] for x in gps_items)
			frappe.throw(
				frappe._("Cannot complete {0} job: Multiple GPS Devices are not allowed on the vehicle (found {1}: {2}). Only 1 GPS Device can be installed.").format(
					task_type, len(gps_items), item_list
				),
				title=frappe._("Multiple GPS Devices")
			)

		# 5. SIM validation
		sim_items = items_by_type.get("SIM", [])
		sim_count = len(sim_items)
		if (gps_items or items_by_type.get("DASHCAM")) and sim_count == 0:
			frappe.throw(
				frappe._("Cannot complete {0} job: At least one SIM (Local or IOT) must remain installed with a GPS Device or Dashcam.").format(task_type),
				title=frappe._("SIM Required"),
			)

		has_gps_and_dashcam = bool(gps_items and items_by_type.get("DASHCAM"))
		if has_gps_and_dashcam and sim_count < 2:
			frappe.throw(
				frappe._("Cannot complete {0} job: GPS Device and Dashcam together require 2 SIMs.").format(task_type),
				title=frappe._("SIM Required"),
			)

		if sim_count == 2 and not has_gps_and_dashcam:
			types = [s["sim_type"] for s in sim_items]
			has_iot = "IOT" in types
			has_local = "LOCAL" in types
			if not (has_iot and has_local):
				frappe.throw(
					frappe._("Cannot complete {0} job: When 2 SIMs are installed on the vehicle, 1 must be IOT and the other must be Local.").format(task_type),
					title=frappe._("Invalid SIM Configuration")
				)
		elif sim_count > 2:
			frappe.throw(
				frappe._("Cannot complete {0} job: Maximum 2 SIMs are allowed on the vehicle (found {1}).").format(task_type, sim_count),
				title=frappe._("Too Many SIMs")
			)

		# 6. Any other accessory (DASHCAM, or other single accessories)
		# Fuel Sensor and Temperature are allowed to have multiple items on the vehicle
		for itype, items_list in items_by_type.items():
			if itype in ("GPS Device", "SIM", "Fuel Sensor", "Temperature", *accessory_units.SERIES):
				continue
			if len(items_list) > 1:
				item_list = ", ".join(x["item"] for x in items_list)
				frappe.throw(
					frappe._("Cannot complete {0} job: Multiple {1} items are not allowed on the vehicle (found {2}: {3}). Only 1 {1} can be installed.").format(
						task_type, itype, len(items_list), item_list
					),
					title=frappe._("Duplicate Accessory Installed")
				)

	def validate_swap_vehicle(self):
		if not self.task_type == "Swap" :
			return

		if not self.new_vehicle_number:
			return

		vehicle_exists = frappe.db.exists("Vehicle", self.new_vehicle_number)
		if vehicle_exists:
			frappe.throw(f"Vehicle{self.new_vehicle_number} already registered in the system.")

	def _validate_vehicle_existence(self):
		if not self.vehicle_number or not self.task_type:
			return

		vehicle_exists = frappe.db.exists("Vehicle", self.vehicle_number)

		if self.task_type == "Installation":
			if vehicle_exists:
				frappe.throw(
					f"Vehicle <b>{self.vehicle_number}</b> is already registered in the system. "
					f"Installation is only for new vehicles.",
					title="Vehicle Already Registered"
				)
		else:
			if not vehicle_exists:
				frappe.throw(
					f"Vehicle <b>{self.vehicle_number}</b> is not registered in the system. "
					f"Please enter a valid vehicle number.",
					title="Vehicle Not Found"
				)

			vehicle_customer = frappe.db.get_value("Vehicle", self.vehicle_number, "custom_customer")
			if vehicle_customer and self.customer and vehicle_customer != self.customer:
				frappe.throw(
					f"Vehicle <b>{self.vehicle_number}</b> belongs to <b>{vehicle_customer}</b>, "
					f"not <b>{self.customer}</b>.",
					title="Customer Mismatch"
				)

	def on_update(self):
		self._sync_task_child_row()
		self._recompute_task_status()

		if self.status in ("In Progress", "In Review"):
			self._sync_changed_item_locks()
			self._update_item_lock_status()

		if self.status == "Cancelled":
			self._unlock_cancelled_job_items()

		if self.status == "Completed":
			token = accessory_units.moving_job.set(self.name)
			try:
				if self.task_type == "Swap":
					self._handle_swap()
				else:
					self._handle_warehouse_movement()
			finally:
				accessory_units.moving_job.reset(token)

			self._unlock_completed_job_items()
			self._update_customer_component_price()

		self._post_chat_message_on_update()

	def _post_chat_message_on_update(self):
		if getattr(self.flags, "from_mobile_api", False) or getattr(self.flags, "skip_chat_message", False):
			return

		doc_before = self.get_doc_before_save()
		if not doc_before:
			return

		# Check if items changed
		before_items = [
			(unit_key(r), r.installed_or_removed, r.get("replace_against"), r.get("replace_against_serial_no"))
			for r in (doc_before.item_installed_removed or [])
		]
		after_items = [
			(unit_key(r), r.installed_or_removed, r.get("replace_against"), r.get("replace_against_serial_no"))
			for r in (self.item_installed_removed or [])
		]
		items_changed = (before_items != after_items) and bool(self.item_installed_removed)

		before_swap_items = [
			(unit_key(r, "items"), getattr(r, "source", None))
			for r in (doc_before.get("items") or [])
		]
		after_swap_items = [
			(unit_key(r, "items"), getattr(r, "source", None))
			for r in (self.get("items") or [])
		]
		swap_items_changed = (before_swap_items != after_swap_items) and bool(self.get("items"))
		if self.task_type == "Swap":
			items_changed = items_changed or swap_items_changed

		# Check if scalars changed
		scalar_fields = ["vehicle_number", "make", "model", "color", "type"]
		if self.task_type == "Swap":
			scalar_fields.extend(["new_vehicle_number", "swap_make", "swap_model", "swap_color", "swap_type"])

		changed_scalars = {}
		for f in scalar_fields:
			b_val = getattr(doc_before, f, None) or ""
			a_val = getattr(self, f, None) or ""
			if str(b_val).strip() != str(a_val).strip() and a_val:
				changed_scalars[f] = a_val

		if not items_changed and not changed_scalars:
			return

		try:
			from fleet.v2.task_v2 import _post_job_update_message
			_post_job_update_message(
				self,
				employee=self.assigned_technician,
				changed_scalars=changed_scalars,
				set_items=True if items_changed else None,
			)
		except Exception as e:
			frappe.log_error(title="Auto Chat Message Error", message=frappe.get_traceback())

	def on_trash(self):
		if self.task:
			frappe.db.delete("Task Job", {"job": self.name, "parent": self.task})
			# Re-sequence idx on remaining rows to avoid numbering gaps
			remaining = frappe.get_all(
				"Task Job",
				filters={"parent": self.task},
				fields=["name"],
				order_by="idx asc",
			)
			for i, row in enumerate(remaining, start=1):
				frappe.db.set_value("Task Job", row.name, "idx", i, update_modified=False)
			frappe.db.set_value("Task", self.task, "modified", frappe.utils.now())
			from fleet.fleet.doctype.task.task import recompute_task_status
			recompute_task_status(self.task)

	###Swap Handling

	def _unlock_cancelled_job_items(self):
		if self.status != "Cancelled":
			return

		if self.task_type == "Swap":
			for row in self.items or []:
				if not row.serial_no and row.items:
					frappe.db.set_value(
						"Item",
						row.items,
						"custom_is_locked",
						0,
						update_modified=False,
					)
		else:
			for row in self.item_installed_removed or []:
				if (
					row.item and not row.serial_no
					and row.installed_or_removed == "Installed"
				):
					frappe.db.set_value(
						"Item",
						row.item,
						"custom_is_locked",
						0,
						update_modified=False,
						)

	def _unlock_completed_job_items(self):
		if self.status != "Completed":
			return

		if self.task_type == "Swap":
			for row in self.items or []:
				if not row.serial_no and row.items:
					frappe.db.set_value(
						"Item",
						row.items,
						"custom_is_locked",
						0,
						update_modified=False,
					)

		else:
			for row in self.item_installed_removed or []:
				if not row.serial_no and row.item:
					frappe.db.set_value(
						"Item",
						row.item,
						"custom_is_locked",
						0,
						update_modified=False,
					)
	def _sync_changed_item_locks(self):
		if self.status not in ("In Progress", "In Review"):
			return

		# Re-Installation selects items already installed on the vehicle.
		# Never unlock them merely because a row is changed/removed from this Job.
		if self.task_type == "Re-Installation":
			return

		before = self.get_doc_before_save()

		if not before:
			return

		if self.task_type == "Swap":
			old_items = {
				row.items
				for row in before.get("items") or []
				if not row.serial_no and row.items
			}

			new_items = {
				row.items
				for row in self.items or []
				if not row.serial_no and row.items
			}

		else:
			old_items = {
				row.item
				for row in before.get("item_installed_removed") or []
				if not row.serial_no and row.item and row.installed_or_removed == "Installed"
			}

			new_items = {
				row.item
				for row in self.item_installed_removed or []
				if not row.serial_no and row.item and row.installed_or_removed == "Installed"
			}

		for item in old_items - new_items:
			frappe.db.set_value(
				"Item",
				item,
				"custom_is_locked",
				0,
				update_modified=False,
			)

		for item in new_items:
			frappe.db.set_value(
				"Item",
				item,
				"custom_is_locked",
				1,
				update_modified=False,
			)
	def _update_item_lock_status(self):
		if self.status not in ("In Progress", "In Review"):
			return

		# Installation / Accessory / Checkup
		if self.task_type != "Swap":
			for row in self.item_installed_removed or []:
				if row.serial_no or not row.item:
					continue

				if row.installed_or_removed == "Installed":
					frappe.db.set_value(
						"Item",
						row.item,
						"custom_is_locked",
						1,
						update_modified=False,
					)

		# Swap
		if self.task_type == "Swap":
			for row in self.items or []:
				if row.serial_no or not row.items:
					continue

				frappe.db.set_value(
					"Item",
					row.items,
					"custom_is_locked",
					1,
					update_modified=False,
				)

	def _handle_swap(self):
		if not self.vehicle_number:
			frappe.throw("Old Vehicle Number is required for Swap.")

		if not self.new_vehicle_number:
			frappe.throw("New Vehicle Number is required for Swap.")

		if not frappe.db.exists("Vehicle", self.vehicle_number):
			frappe.throw(
				f"Old Vehicle <b>{self.vehicle_number}</b> not found."
			)

		new_vehicle_number = self.new_vehicle_number.replace(" ", "").upper()

		if frappe.db.exists("Vehicle", new_vehicle_number):
			frappe.throw(
				f"New Vehicle <b>{new_vehicle_number}</b> already exists."
			)

		if not self.customer_warehouse:
			frappe.throw("Customer warehouse not set.")

		if not self.technician_warehouse:
			frappe.throw("Technician warehouse not set.")


		removal_rows = [
			row
			for row in (self.get("item_installed_removed") or [])
			if row.installed_or_removed == "Removed" and row.item
		]

		old_vehicle = frappe.get_doc(
			"Vehicle",
			self.vehicle_number,
		)

		old_vehicle_items = {
			unit_key(row): row
			for row in old_vehicle.get("custom_vehicle_item", [])
			if row.item and row.status == "Installed"
		}

		if removal_rows:
			# Validate that every removed item is actually installed
			missing = [
				row.item
				for row in removal_rows
				if unit_key(row) not in old_vehicle_items
			]

			if missing:
				frappe.throw(
					f"Cannot complete — the following item(s) are not installed on vehicle "
					f"<b>{self.vehicle_number}</b>:<br>"
					+ "<br>".join(missing)
				)

			# Reused items stay in the customer warehouse for the new vehicle.
			install_item_codes = {unit_key(row, "items") for row in (self.get("items") or []) if row.items}
			returned_rows = [row for row in removal_rows if unit_key(row) not in install_item_codes]
			if returned_rows:
				for row in returned_rows:
					qty = frappe.db.get_value(
						"Bin", {"item_code": row.item, "warehouse": self.customer_warehouse}, "actual_qty"
					) or 0
					if qty <= 0:
						frappe.throw(
							f"Item <b>{row.item}</b> is not available in Customer Warehouse "
							f"<b>{self.customer_warehouse}</b>."
						)

				removal_stock_entry = frappe.get_doc({
					"doctype": "Stock Entry",
					"stock_entry_type": "Material Transfer",
					"company": frappe.db.get_value("Warehouse", self.customer_warehouse, "company"),
					"custom_job": self.name,
					"items": [{
						"item_code": row.item, "qty": 1, **stock_fields(row),
						"s_warehouse": self.customer_warehouse,
						"t_warehouse": self.technician_warehouse,
					} for row in returned_rows],
				})
				removal_stock_entry.insert(ignore_permissions=True)
				removal_stock_entry.submit()
				accessory_units.verify_destination(returned_rows, self.technician_warehouse, removal_stock_entry.company)

				from fleet.custom_py.item_warehouse import update_item_warehouse

				for row in returned_rows:
					update_item_warehouse(row.item, self.technician_warehouse)

			for row in removal_rows:
				vehicle_item = old_vehicle_items[unit_key(row)]
				vehicle_item.status = "Removed"
				vehicle_item.date_of_removal = self.date

			for row in removal_rows:
				if getattr(row, "serial_no", None):
					continue
				frappe.db.set_value(
					"Item",
					row.item,
					"custom_is_locked",
					0,
					update_modified=False,
				)

		# Ensure all items being installed on new vehicle that originate from old vehicle are marked as Removed on old vehicle
		for row in (self.get("items") or []):
			if row.items and unit_key(row, "items") in old_vehicle_items:
				vehicle_item = old_vehicle_items[unit_key(row, "items")]
				vehicle_item.status = "Removed"
				vehicle_item.date_of_removal = self.date

		old_vehicle.flags.updated_from_job_document = 1
		old_vehicle.save(
			ignore_permissions=True
		)


		items_to_install = [
			row
			for row in (self.get("items") or [])
			if row.items
		]

		tech_items_to_install = [
			row
			for row in items_to_install
			if getattr(row, "source", None) == "Technician"
			or (getattr(row, "source", None) != "Old Vehicle" and unit_key(row, "items") not in old_vehicle_items)
		]

		if tech_items_to_install:
			for row in tech_items_to_install:
				actual_qty = frappe.db.get_value(
					"Bin",
					{
						"item_code": row.items,
						"warehouse": self.technician_warehouse,
					},
					"actual_qty",
				) or 0

				if actual_qty <= 0:
					frappe.throw(
						f"Item <b>{row.items}</b> is not available in Technician Warehouse "
						f"<b>{self.technician_warehouse}</b>."
					)

			company = frappe.db.get_value(
				"Warehouse",
				self.technician_warehouse,
				"company",
			)

			install_stock_entry = frappe.get_doc({
				"doctype": "Stock Entry",
				"stock_entry_type": "Material Transfer",
				"company": company,
				"custom_job": self.name,
				"items": [
					{
						"item_code": row.items, **stock_fields(row),
						"qty": 1,
						"s_warehouse": self.technician_warehouse,
						"t_warehouse": self.customer_warehouse,
					}
					for row in tech_items_to_install
				],
			})

			install_stock_entry.insert(
				ignore_permissions=True
			)
			install_stock_entry.submit()
			accessory_units.verify_destination(tech_items_to_install, self.customer_warehouse, company, "items")

		if items_to_install:
			from fleet.custom_py.item_warehouse import update_item_warehouse

			for row in items_to_install:
				update_item_warehouse(
					row.items,
					self.customer_warehouse,
				)

		new_vehicle = frappe.get_doc({
			"doctype": "Vehicle",
			"license_plate": new_vehicle_number,
			"make": self.swap_make,
			"model": self.swap_model,
			"color": self.swap_color,
			"custom_vehicle_type": self.swap_type or None,
			"custom_customer": self.customer or None,
		})

		for row in items_to_install:
			is_from_tech = (
				getattr(row, "source", None) == "Technician"
				or (getattr(row, "source", None) != "Old Vehicle" and unit_key(row, "items") not in old_vehicle_items)
			)
			is_ch = 1 if is_from_tech else 0
			new_vehicle.append(
				"custom_vehicle_item",
				{
					"item": row.items, **vehicle_fields(row, self.name),
					"item_type": row.item_type,
					"status": "Installed",
					"date_of_installation": self.date,
					"is_chargeable": is_ch,
					"chargeable_reason": self.chargeable_reason if is_ch else None,
					"chargeable_reason_description": self.chargeable_reason_description if is_ch else None,
				},
			)

		new_vehicle.flags.updated_from_job_document = 1
		new_vehicle.insert(
			ignore_permissions=True
		)

		for row in items_to_install:
			if getattr(row, "serial_no", None):
				continue
			frappe.db.set_value(
				"Item",
				row.items,
				"custom_is_locked",
				1,
				update_modified=False,
			)
		self._attach_job_images_to_vehicle(
			new_vehicle_number
		)

		frappe.msgprint(
			f"Vehicle Swap completed.<br>"
			f"Old Vehicle: <b>{self.vehicle_number}</b><br>"
			f"New Vehicle: <b>{new_vehicle_number}</b><br>"
			f"Items Removed: <b>{len(removal_rows)}</b><br>"
			f"Items Installed: <b>{len(items_to_install)}</b>",
			alert=True,
		)

	def _create_swap_stock_entry(self, rows, source_warehouse, target_warehouse):
		if not rows:
			return

		company = frappe.db.get_value(
			"Warehouse",
			source_warehouse,
			"company",
		)

		stock_entry = frappe.get_doc({
			"doctype": "Stock Entry",
			"stock_entry_type": "Material Transfer",
			"company": company,
			"custom_job": self.name,
			"items": [
				{
					"item_code": row.items, **stock_fields(row),
					"qty": 1,
					"s_warehouse": source_warehouse,
					"t_warehouse": target_warehouse,
				}
				for row in rows
			],
		})

		stock_entry.insert(ignore_permissions=True)
		stock_entry.submit()

		from fleet.custom_py.item_warehouse import update_item_warehouse

		for row in rows:
			update_item_warehouse(row.items, target_warehouse)

	#####


	# Private helpers
	def _set_vehicle_number(self):
		if self.vehicle_number:
			self.vehicle_number = self.vehicle_number.replace(" ", "").upper()

	def _fetch_vehicle_details(self):
		if not self.vehicle_number or self.task_type == "Installation":
			return

		vehicle = frappe.db.get_value(
			"Vehicle",
			self.vehicle_number,
			["make", "model", "color", "custom_vehicle_type"],
			as_dict=True
		)
		if vehicle:
			if not self.make:
				self.make  = vehicle.make
			if not self.model:
				self.model = vehicle.model
			if not self.color:
				self.color = vehicle.color
			if not self.type:
				self.type  = vehicle.custom_vehicle_type

	def _set_date_from_task(self):
		if not self.date and self.task:
			task_date = frappe.db.get_value("Task", self.task, "custom_date")
			if task_date:
				self.date = task_date
		if not getattr(self, "creation_date", None) and self.date:
			self.creation_date = self.date

	def _vehicle_strip(self):
		if self.vehicle_number and self.task_type == "Installation":
			self.vehicle_number = self.vehicle_number.strip()

	def _fetch_technician_warehouse(self):
		if not self.assigned_technician:
			return

		company = frappe.db.get_single_value("Global Defaults", "default_company")
		if not company:
			frappe.throw(frappe._("Set Default Company in Global Defaults before assigning Job warehouses."))

		# Only re-derive if technician changed (or it's a new doc)
		before = self.get_doc_before_save()
		if before and before.get("assigned_technician") == self.assigned_technician and self.technician_warehouse and frappe.db.get_value("Warehouse", self.technician_warehouse, "company") == company:
			return  # technician unchanged, don't touch warehouse

		wh = frappe.db.get_value(
			"Warehouse", {"custom_employee": self.assigned_technician, "disabled": 0, "is_group": 0, "company": company}, "name"
		)
		self.technician_warehouse = wh or None

	def _fetch_customer_warehouse(self):
		if not self.customer:
			return

		company = frappe.db.get_single_value("Global Defaults", "default_company")
		if not company:
			frappe.throw(frappe._("Set Default Company in Global Defaults before assigning Job warehouses."))

		# Only re-derive if customer changed (or it's a new doc)
		before = self.get_doc_before_save()
		if before and before.get("customer") == self.customer and self.customer_warehouse and frappe.db.get_value("Warehouse", self.customer_warehouse, "company") == company:
			return  # customer unchanged, don't touch warehouse

		wh = frappe.db.get_value(
			"Warehouse",
			{"custom_customer_name": self.customer, "disabled": 0, "is_group": 0, "company": company},
			"name"
		)
		self.customer_warehouse = wh or None

	def _sync_task_child_row(self):
		if not self.task:
			return
		try:
			frappe.db.set_value(
				"Task Job",
				{"job": self.name, "parent": self.task},
				"status",
				self.status
			)
		except Exception:
			frappe.log_error(frappe.get_traceback(), "Job sync task child row failed")

	def _recompute_task_status(self):
		if not self.task:
			return
		try:
			from fleet.fleet.doctype.task.task import recompute_task_status
			recompute_task_status(self.task)
		except Exception:
			pass

	def _handle_warehouse_movement(self):
		if not self.item_installed_removed:
			return

		# Guard against duplicate stock entries on re-saving Completed jobs
		if frappe.db.exists("Stock Entry", {"custom_job": self.name, "docstatus": 1}):
			return
		if frappe.db.exists("Material Transfer", {"job": self.name, "workflow_state": "Approved"}):
			return

		# For Removal jobs where all items remained with Customer (so no Stock Entry was created),
		# check if vehicle items are already marked Removed to avoid repeated execution
		if self.task_type == "Removal" and self.vehicle_number and frappe.db.exists("Vehicle", self.vehicle_number):
			vehicle = frappe.get_doc("Vehicle", self.vehicle_number)
			v_items = {unit_key(r): r for r in vehicle.get("custom_vehicle_item", [])}
			if self.item_installed_removed and all(
				v_items.get(unit_key(r)) and v_items[unit_key(r)].status == "Removed"
				for r in self.item_installed_removed
			):
				return

		if self._create_stock_entries():
			self._update_vehicle_items()

	def _create_stock_entries(self):
		# Idempotent guard — skip if already submitted for this job
		if frappe.db.exists("Stock Entry", {"custom_job": self.name, "docstatus": 1}):
			return False
		if frappe.db.exists("Material Transfer", {"job": self.name, "workflow_state": "Approved"}):
			return False
		if not self.technician_warehouse:
			frappe.throw("Technician warehouse not set. Cannot create stock movement.")
		if not self.customer_warehouse:
			frappe.throw("Customer warehouse not set. Cannot create stock movement.")

		installed = [r for r in self.item_installed_removed if r.installed_or_removed == "Installed"]
		removed   = [r for r in self.item_installed_removed if r.installed_or_removed == "Removed"]

		removed_to_tech = []
		removed_to_cust = []

		if self.task_type == "Removal":
			# For Removal jobs: all removed items move to technician warehouse via Material Transfer,
			# even if destination is Customer.
			removed_to_tech = removed
		elif hasattr(self, "removal_items") and self.removal_items:
			dest_by_item = {r.item: (r.destination or "").strip() for r in self.removal_items if r.item}
			for r in removed:
				dest = "" if r.serial_no else dest_by_item.get(r.item, "")
				if dest in ("Customer", "customer"):
					removed_to_cust.append(r)
				else:
					removed_to_tech.append(r)
		else:
			removed_to_tech = removed

		# For items staying with customer, ensure item current warehouse is customer warehouse
		if removed_to_cust:
			from fleet.custom_py.item_warehouse import update_item_warehouse
			for r in removed_to_cust:
				update_item_warehouse(r.item, self.customer_warehouse)

		# For Removal jobs: use Material Transfer (Customer to Technician) instead of direct Stock Entry
		if self.task_type == "Removal":
			if removed_to_tech:
				self._create_removal_material_transfer(removed_to_tech)
			return True

		# For Removed items moving to technician — verify each exists in customer warehouse before moving
		if removed_to_tech:
			missing_items = []
			for r in removed_to_tech:
				qty = frappe.db.get_value(
					"Bin",
					{"item_code": r.item, "warehouse": self.customer_warehouse},
					"actual_qty"
				) or 0
				if qty <= 0:
					missing_items.append(r.item)
			if missing_items:
				frappe.throw(
					f"Cannot complete — the following item(s) are not in customer warehouse "
					f"<b>{self.customer_warehouse}</b>:<br>"
					+ "<br>".join(missing_items)
				)

		# Verify every installed item before changing warehouse metadata.
		installed_to_transfer = []
		already_with_customer = []
		missing_installed = []
		for r in installed:
			if r.serial_no:
				installed_to_transfer.append(r)
				continue
			qty = flt(frappe.db.get_value(
				"Bin", {"item_code": r.item, "warehouse": self.technician_warehouse}, "actual_qty"
			))
			if qty >= 1:
				installed_to_transfer.append(r)
			elif flt(frappe.db.get_value(
				"Bin", {"item_code": r.item, "warehouse": self.customer_warehouse}, "actual_qty"
			)) >= 1:
				already_with_customer.append(r)
			else:
				missing_installed.append(r.item)
		if missing_installed:
			frappe.throw(frappe._(
				"Cannot complete Job. Installed items need at least 1 unit in technician warehouse {0} "
				"or must already exist in customer warehouse {1}: {2}"
			).format(
				frappe.utils.escape_html(self.technician_warehouse),
				frappe.utils.escape_html(self.customer_warehouse),
				", ".join(frappe.utils.escape_html(item) for item in missing_installed),
			))
		if already_with_customer:
			from fleet.custom_py.item_warehouse import update_item_warehouse
			for r in already_with_customer:
				update_item_warehouse(r.item, self.customer_warehouse)

		if installed_to_transfer:
			self._create_installation_material_transfer(installed_to_transfer)

		# Removed items retain their existing customer-to-technician movement.
		for items, src, tgt in [
			(removed_to_tech, self.customer_warehouse, self.technician_warehouse),
		]:
			if not items:
				continue
			company = frappe.db.get_value("Warehouse", src, "company")
			se = frappe.get_doc({
				"doctype": "Stock Entry",
				"stock_entry_type": "Material Transfer",
				"company": company,
				"custom_job": self.name,
				"items": [
					{"item_code": r.item, "qty": 1, "s_warehouse": src, "t_warehouse": tgt, **stock_fields(r)}
					for r in items
				],
			})
			se.insert(ignore_permissions=True)
			se.submit()
			accessory_units.verify_destination(items, tgt, company)
			frappe.msgprint(f"Stock moved: {len(items)} item(s) → {tgt}", alert=True)

			from fleet.custom_py.item_warehouse import update_item_warehouse
			for r in items:
				update_item_warehouse(r.item, tgt)

		return True

	def _create_installation_material_transfer(self, items):
		from frappe.model.workflow import run_workflow_transition

		mt = frappe.get_doc({
			"doctype": "Material Transfer", "source": self.technician_warehouse,
			"target": self.customer_warehouse, "purpose": "Technician to Customer",
			"job": self.name,
			"items": [{"item": row.item, "serial_no": row.serial_no} for row in items],
		})
		mt.insert(ignore_permissions=True)
		mt = run_workflow_transition(mt, "Transfer Material")
		mt = run_workflow_transition(mt, "Approve")
		if mt.workflow_state != "Approved" or not frappe.db.get_value("Material Transfer", mt.name, "stock_entry"):
			frappe.throw(frappe._("Job Material Transfer was not approved with a Stock Entry."))
		return mt.name

	def _create_removal_material_transfer(self, items):
		if not items:
			return None

		missing_items = []
		for r in items:
			qty = frappe.db.get_value(
				"Bin",
				{"item_code": r.item, "warehouse": self.customer_warehouse},
				"actual_qty"
			) or 0
			if qty <= 0:
				missing_items.append(r.item)
		if missing_items:
			frappe.throw(
				f"Cannot complete — the following item(s) are not in customer warehouse "
				f"<b>{self.customer_warehouse}</b>:<br>"
				+ "<br>".join(missing_items)
			)

		mt = frappe.new_doc("Material Transfer")
		mt.source = self.customer_warehouse
		mt.target = self.technician_warehouse
		mt.purpose = "Customer to Technician"
		mt.job = self.name
		for r in items:
			mt.append("items", {
				"item": r.item, "serial_no": r.serial_no,
				"item_name": getattr(r, "item_name", None) or frappe.db.get_value("Item", r.item, "item_name"),
				"item_type": getattr(r, "item_type", None) or frappe.db.get_value("Item", r.item, "custom_item_type"),
				"brand": getattr(r, "brand", None) or frappe.db.get_value("Item", r.item, "brand"),
			})

		mt.insert(ignore_permissions=True)
		from frappe.model.workflow import run_workflow_transition

		mt = run_workflow_transition(mt, "Transfer Material")
		mt = run_workflow_transition(mt, "Approve")
		if mt.workflow_state != "Approved" or not frappe.db.get_value("Material Transfer", mt.name, "stock_entry"):
			frappe.throw(frappe._("Removal Material Transfer was not approved with a Stock Entry."))

		frappe.msgprint(
			f"Material Transfer <b>{mt.name}</b> created: {len(items)} item(s) → {self.technician_warehouse}",
			alert=True
		)
		return mt.name

	def _update_vehicle_items(self):
		if not self.vehicle_number:
			return

		task_type = self.task_type or ""

		if task_type == "Installation":
			self._handle_installation_vehicle()
		elif task_type == "Removal":
			self._handle_removal_vehicle()
		elif task_type == "Checkup":
			self._handle_checkup_vehicle()
		elif task_type == "Accessory":
			self._handle_accessory_vehicle()
		elif task_type == "Re-Installation":
			self._handle_reinstallation_vehicle()

	# Installation

	def _handle_installation_vehicle(self):
		"""
		New vehicle for customer — must NOT already exist.
		If it exists, technician entered wrong vehicle number.
		Create vehicle, map customer, add all items as Installed.
		"""
		if frappe.db.exists("Vehicle", self.vehicle_number):
			frappe.throw(
				f"Vehicle <b>{self.vehicle_number}</b> already exists in the system. "
				f"For Task Type <b>Installation</b> the vehicle should be new. "
				f"Please check the vehicle number."
			)

		vehicle = frappe.get_doc({
			"doctype": "Vehicle",
			"license_plate": self.vehicle_number,
			"custom_cleaned_licence_plate_number": self.vehicle_number,
			"make" : self.make,
			"model" : self.model,
			"color" : self.color,
			"custom_vehicle_type": self.type or None,
			"custom_customer": self.customer or None,
			"custom_branch": self.flags.selected_branch or None,
		})
		for row in self.item_installed_removed:
			is_ch = 1
			reason = getattr(row, "chargeable_reason", None) or self.chargeable_reason or None
			desc = getattr(row, "chargeable_reason_description", None) or self.chargeable_reason_description or None
			vehicle.append("custom_vehicle_item", {
				**vehicle_fields(row, self.name),
				"item":      row.item,
				"item_type": row.item_type,
				"status":    "Installed",
				"date_of_installation": self.date,
				"is_chargeable": 1,
				"chargeable_reason": reason,
				"chargeable_reason_description": desc,
			})

		vehicle.flags.updated_from_job_document = 1
		vehicle.insert(ignore_permissions=True)

		for row in self.item_installed_removed:
			if row.item and not row.serial_no:
				frappe.db.set_value(
					"Item",
					row.item,
					"custom_is_locked",
					1,
					update_modified=False,
				)
		# Create Vehicle Transfer Log for new installation
		log = frappe.get_doc({
			"doctype": "Vehicle Transfer Log",
			"vehicle": self.vehicle_number,
			"customer": self.customer,
			"transfer_date": self.date or frappe.utils.today()
		})
		log.insert(ignore_permissions=True)

		self._attach_job_images_to_vehicle(self.vehicle_number)
		frappe.msgprint(
			f"Vehicle <b>{self.vehicle_number}</b> created and items recorded.", alert=True
		)

	# Removal

	def _handle_removal_vehicle(self):
		"""
		Removing items from an existing vehicle.
		Vehicle must exist.
		Every item in the job table must exist in custom_vehicle_item — hard error if not.
		"""
		if not frappe.db.exists("Vehicle", self.vehicle_number):
			frappe.throw(
				f"Vehicle <b>{self.vehicle_number}</b> not found. "
				f"Cannot process Removal for a vehicle that does not exist."
			)

		vehicle = frappe.get_doc("Vehicle", self.vehicle_number)
		if self.flags.selected_branch:
			vehicle.custom_branch = self.flags.selected_branch
		vehicle_items = {unit_key(r): r for r in vehicle.get("custom_vehicle_item", []) if not r.serial_no or r.status == "Installed"}

		# Validate all items exist on vehicle before making any changes
		missing = [row.item for row in self.item_installed_removed if unit_key(row) not in vehicle_items]
		if missing:
			frappe.throw(
				f"Cannot complete — the following item(s) are not installed on vehicle "
				f"<b>{self.vehicle_number}</b>:<br>"
				+ "<br>".join(missing)
			)

		for row in self.item_installed_removed:
			vi        = vehicle_items[unit_key(row)]
			vi.status = "Removed"
			vi.date_of_removal   = self.date

		self._set_chargeable_on_matched_vehicle_items(vehicle)

		vehicle.flags.updated_from_job_document = 1
		vehicle.save(ignore_permissions=True)

		for row in self.item_installed_removed:
			if row.item and not row.serial_no:
				frappe.db.set_value(
					"Item",
					row.item,
					"custom_is_locked",
					0,
					update_modified=False,
				)

		self._attach_job_images_to_vehicle(self.vehicle_number)

	# Checkup

	def _handle_checkup_vehicle(self):
		"""
		Servicing an existing vehicle — vehicle must exist.

		Removed rows:
		  - Item not on vehicle → hard error
		  - Item on vehicle     → set status Removed + date

		Installed rows:
		  - Item on vehicle (any status) → set status Installed + date
		  - Item not on vehicle          → add new row as Installed
		"""
		if not frappe.db.exists("Vehicle", self.vehicle_number):
			frappe.throw(
				f"Vehicle <b>{self.vehicle_number}</b> not found. "
				f"Checkup requires an existing vehicle."
			)

		vehicle = frappe.get_doc("Vehicle", self.vehicle_number)
		if self.flags.selected_branch:
			vehicle.custom_branch = self.flags.selected_branch
		vehicle_items = {unit_key(r): r for r in vehicle.get("custom_vehicle_item", []) if not r.serial_no or r.status == "Installed"}

		# Validate removals first — fail before making any changes
		removal_errors = [
			row.item for row in self.item_installed_removed
			if row.installed_or_removed == "Removed" and unit_key(row) not in vehicle_items
		]
		if removal_errors:
			frappe.throw(
				f"Cannot complete — the following item(s) are not installed on vehicle "
				f"<b>{self.vehicle_number}</b> hence cannot be removed:<br>"
				+ "<br>".join(removal_errors)
			)

		for row in self.item_installed_removed:
			if row.installed_or_removed == "Removed":
				vi        = vehicle_items[unit_key(row)]
				vi.status = "Removed"
				vi.date_of_removal   = self.date

			elif row.installed_or_removed == "Installed":
				is_ch = 1 if getattr(row, "is_chargeable", 0) else 0
				reason = (getattr(row, "chargeable_reason", None) or self.chargeable_reason) if is_ch else None
				desc = (getattr(row, "chargeable_reason_description", None) or self.chargeable_reason_description) if is_ch else None
				if unit_key(row) in vehicle_items:
					# Update status to Installed + date regardless of previous status
					vi        = vehicle_items[unit_key(row)]
					vi.status = "Installed"
					vi.date_of_installation   = self.date
					vi.date_of_removal = None
					vi.is_chargeable = is_ch
					vi.chargeable_reason = reason
					vi.chargeable_reason_description = desc
				else:
					# Not on vehicle yet — add fresh
					vehicle.append("custom_vehicle_item", {
						**vehicle_fields(row, self.name),
						"item":      row.item,
						"item_type": row.item_type,
						"status":    "Installed",
						"date_of_installation":      self.date,
						"is_chargeable": is_ch,
						"chargeable_reason": reason,
						"chargeable_reason_description": desc,
					})

		self._set_chargeable_on_matched_vehicle_items(vehicle)

		if self.make:
			vehicle.make = self.make
		if self.model:
			vehicle.model = self.model
		if self.color:
			vehicle.color = self.color
		if self.type:
			vehicle.custom_vehicle_type = self.type

		vehicle.flags.updated_from_job_document = 1
		vehicle.save(ignore_permissions=True)

		for row in self.item_installed_removed:
			if not row.item or row.serial_no:
				continue

			if row.installed_or_removed == "Removed":
				frappe.db.set_value(
					"Item",
					row.item,
					"custom_is_locked",
					0,
					update_modified=False,
				)

			elif row.installed_or_removed == "Installed":
				frappe.db.set_value(
					"Item",
					row.item,
					"custom_is_locked",
					1,
					update_modified=False,
				)

		self._attach_job_images_to_vehicle(self.vehicle_number)

	# Accessory

	def _handle_accessory_vehicle(self):
		"""
		Adding accessories to an existing vehicle — vehicle must exist.

		  - Same item + status Installed → update date only
		  - Same item + status Removed   → update status to Installed + date
		  - Item not on vehicle          → add new row as Installed
		"""
		if not frappe.db.exists("Vehicle", self.vehicle_number):
			frappe.throw(
				f"Vehicle <b>{self.vehicle_number}</b> not found. "
				f"Accessory installation requires an existing vehicle."
			)

		vehicle = frappe.get_doc("Vehicle", self.vehicle_number)
		if self.flags.selected_branch:
			vehicle.custom_branch = self.flags.selected_branch
		vehicle_items = {unit_key(r): r for r in vehicle.get("custom_vehicle_item", []) if not r.serial_no or r.status == "Installed"}

		for row in self.item_installed_removed:
			is_ch = 1
			reason = getattr(row, "chargeable_reason", None) or self.chargeable_reason or None
			desc = getattr(row, "chargeable_reason_description", None) or self.chargeable_reason_description or None
			if unit_key(row) in vehicle_items:
				vi        = vehicle_items[unit_key(row)]
				vi.status = "Installed"
				vi.date_of_installation   = self.date
				vi.is_chargeable = 1
				vi.chargeable_reason = reason if is_ch else None
				vi.chargeable_reason_description = desc if is_ch else None
			else:
				vehicle.append("custom_vehicle_item", {
					**vehicle_fields(row, self.name),
					"item":      row.item,
					"item_type": row.item_type,
					"status":    "Installed",
					"date_of_installation":      self.date,
					"is_chargeable": 1,
					"chargeable_reason": reason if is_ch else None,
					"chargeable_reason_description": desc if is_ch else None,
				})

		self._set_chargeable_on_matched_vehicle_items(vehicle)

		vehicle.flags.updated_from_job_document = 1
		vehicle.save(ignore_permissions=True)
		for row in self.item_installed_removed:
			if row.item and not row.serial_no:
				frappe.db.set_value(
					"Item",
					row.item,
					"custom_is_locked",
					1,
					update_modified=False,
				)
		self._attach_job_images_to_vehicle(self.vehicle_number)

	# Re-Installation

	def _handle_reinstallation_vehicle(self):
		"""
		Re-Installation handling for vehicle items:
		  - Vehicle must already exist.
		  - Items being installed must NOT already be installed on the vehicle.
		    If the same item is already installed on the vehicle, throw an error.
		  - If a new item is provided, add it to the vehicle items as Installed.
		  - If an existing vehicle item was previously removed, set its status back to Installed.
		  - Lock installed items.
		  - Apply chargeable status to matched vehicle items.
		"""
		if not frappe.db.exists("Vehicle", self.vehicle_number):
			frappe.throw(
				f"Vehicle <b>{self.vehicle_number}</b> not found. "
				f"Re-Installation requires an existing vehicle."
			)

		vehicle = frappe.get_doc("Vehicle", self.vehicle_number)

		# Currently installed items on the vehicle
		installed_vehicle_items = {
			unit_key(r): r
			for r in vehicle.get("custom_vehicle_item", [])
			if r.item and r.status == "Installed"
		}

		# Validate that none of the items being installed are already installed on the vehicle
		already_installed = [
			row.item
			for row in (self.item_installed_removed or [])
			if row.item and row.installed_or_removed == "Installed" and unit_key(row) in installed_vehicle_items
		]

		if already_installed:
			frappe.throw(
				f"Cannot complete Re-Installation. The following item(s) are already "
				f"installed on Vehicle <b>{self.vehicle_number}</b>:<br>"
				+ "<br>".join(already_installed)
			)

		vehicle_items_map = {
			unit_key(r): r
			for r in vehicle.get("custom_vehicle_item", [])
			if r.item and not r.serial_no
		}

		for row in self.item_installed_removed or []:
			if not row.item or row.installed_or_removed != "Installed":
				continue

			is_ch = 1 if getattr(row, "is_chargeable", 0) else (1 if self.is_chargeable else 0)
			reason = (getattr(row, "chargeable_reason", None) or self.chargeable_reason or None) if is_ch else None
			desc = (getattr(row, "chargeable_reason_description", None) or self.chargeable_reason_description or None) if is_ch else None
			if unit_key(row) in vehicle_items_map:
				# Update status of existing item on vehicle
				vi = vehicle_items_map[unit_key(row)]
				vi.status = "Installed"
				vi.date_of_installation = self.date
				vi.date_of_removal = None
				vi.is_chargeable = is_ch
				vi.chargeable_reason = reason if is_ch else None
				vi.chargeable_reason_description = desc if is_ch else None
			else:
				# Add new item to vehicle
				vehicle.append("custom_vehicle_item", {
					**vehicle_fields(row, self.name),
					"item": row.item,
					"item_type": row.item_type,
					"item_name": row.item_name,
					"brand": row.brand,
					"status": "Installed",
					"date_of_installation": self.date,
					"is_chargeable": is_ch,
					"chargeable_reason": reason if is_ch else None,
					"chargeable_reason_description": desc if is_ch else None,
				})

		self._set_chargeable_on_matched_vehicle_items(vehicle)

		vehicle.flags.updated_from_job_document = 1
		vehicle.save(ignore_permissions=True)

		# Lock installed items
		for row in self.item_installed_removed or []:
			if row.item and not row.serial_no and row.installed_or_removed == "Installed":
				frappe.db.set_value(
					"Item",
					row.item,
					"custom_is_locked",
					1,
					update_modified=False,
				)

		self._attach_job_images_to_vehicle(self.vehicle_number)

	def _set_chargeable_on_matched_vehicle_items(self, vehicle):
		"""
		For existing-vehicle task types, only items present in the Job's
		item_installed_removed table are marked chargeable when the Job is chargeable.
		All other vehicle rows are left as they are.
		Also, installed items should be considered chargeable only when their corresponding
		Vehicle Master item is marked Chargeable.
		"""
		job_items_map = {
			row.item: row
			for row in (self.item_installed_removed or [])
			if row.item and not row.serial_no
		}

		for vehicle_row in vehicle.get("custom_vehicle_item", []):
			if vehicle_row.item in job_items_map:
				row = job_items_map[vehicle_row.item]
				if self.task_type == "Removal" or getattr(row, "installed_or_removed", "Installed") == "Removed":
					vehicle_row.is_chargeable = 0
					vehicle_row.chargeable_reason = None
					vehicle_row.chargeable_reason_description = None
				elif getattr(row, "installed_or_removed", "Installed") == "Installed":
					if self.task_type in ["Installation", "Accessory"]:
						is_ch = 1
					elif self.task_type == "Re-Installation":
						is_ch = 1 if getattr(row, "is_chargeable", 0) else (1 if self.is_chargeable else 0)
					else:
						is_ch = 1 if getattr(row, "is_chargeable", 0) else 0
					vehicle_row.is_chargeable = is_ch
					vehicle_row.chargeable_reason = (getattr(row, "chargeable_reason", None) or self.chargeable_reason) if is_ch else None
					vehicle_row.chargeable_reason_description = (getattr(row, "chargeable_reason_description", None) or self.chargeable_reason_description) if is_ch else None

	def _attach_job_images_to_vehicle(self, vehicle_number):
		for row in self.job_images:
			if not row.image:
				continue
			if frappe.db.exists("File", {
				"file_url":            row.image,
				"attached_to_doctype": "Vehicle",
				"attached_to_name":    vehicle_number,
			}):
				continue
			try:
				frappe.get_doc({
					"doctype":             "File",
					"file_url":            row.image,
					"attached_to_doctype": "Vehicle",
					"attached_to_name":    vehicle_number,
					"is_private":          0,
				}).insert(ignore_permissions=True)
			except FileNotFoundError:
				frappe.logger("fleet").warning(
					"Skipping missing image %s while attaching Job %s images to Vehicle %s",
					row.image, self.name, vehicle_number,
				)

	def _update_customer_component_price(self):
		if not self.customer or not self.item_installed_removed:
			return

		try:
			frappe.db.sql("SELECT name FROM `tabCustomer` WHERE name = %s FOR UPDATE", (self.customer,))
			customer = frappe.get_doc("Customer", self.customer)
			from fleet.billing.component_prices import get_selling_price
			updated = False
			for row in self.item_installed_removed:
				if row.installed_or_removed != "Installed" or row.serial_no:
					continue

				item_group = frappe.db.get_value("Item", row.item, "item_group")
				if not item_group:
					continue
				if customer.get("custom_customer_component_price", {"item_group": item_group}):
					continue
				price = get_selling_price(customer, row.item, self.completed_on_support or nowdate())
				if not price:
					continue
				customer.append("custom_customer_component_price", {
					"item_group": item_group,
					"default_price": price.rate,
					"use_selling_price": 1,
					"effective_from": self.completed_on_support or nowdate(),
					"last_vehicle": self.vehicle_number,
					"last_job": self.name,
					"customer_price": price.rate,
					"price_currency": price.currency,
				})
				updated = True

			if updated:
				customer.save(ignore_permissions=True)
		except Exception:
			frappe.log_error(frappe.get_traceback(), "Failed to update customer component price on job completion")


# Item search by warehouse

# @frappe.whitelist()
# @frappe.validate_and_sanitize_search_inputs
# def get_items_in_warehouse(doctype, txt, searchfield, start, page_len, filters):
# 	warehouse = filters.get("warehouse") if filters else None
# 	if not warehouse:
# 		return []
# 	txt_filter = f"%{txt}%" if txt else "%"
# 	return frappe.db.sql(
# 		"""
# 		SELECT i.name, i.item_name
# 		FROM `tabItem` i
# 		INNER JOIN `tabBin` b ON b.item_code = i.name
# 		WHERE b.warehouse = %(warehouse)s
# 		  AND b.actual_qty > 0
# 		  AND i.disabled = 0
# 		  AND (i.name LIKE %(txt)s OR i.item_name LIKE %(txt)s)
# 		ORDER BY i.item_name
# 		LIMIT %(start)s, %(page_len)s
# 		""",
# 		{"warehouse": warehouse, "txt": txt_filter, "start": start, "page_len": page_len},
# 	)

@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def get_items_in_warehouse(
	doctype,
	txt,
	searchfield,
	start,
	page_len,
	filters,
):
	warehouse = filters.get("warehouse")
	custom_is_locked = filters.get("custom_is_locked")

	if not warehouse:
		return []

	conditions = [
		"b.warehouse = %(warehouse)s",
		"b.actual_qty > 0",
		"i.disabled = 0",
	]

	values = {
		"warehouse": warehouse,
		"txt": f"%{txt}%",
		"start": start,
		"page_len": page_len,
	}

	if str(custom_is_locked) == "0":
		conditions.append(
			"IFNULL(i.custom_is_locked, 0) = 0"
		)

	conditions.append("""
		(
			i.name LIKE %(txt)s
			OR i.item_name LIKE %(txt)s
		)
	""")

	return frappe.db.sql(
		f"""
		SELECT
			i.name,
			i.item_name
		FROM `tabItem` i
		INNER JOIN `tabBin` b
			ON b.item_code = i.name
		WHERE
			{" AND ".join(conditions)}
		ORDER BY
			i.item_name ASC
		LIMIT %(start)s, %(page_len)s
		""",
		values,
	)


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def get_reinstallation_items(
	doctype,
	txt,
	searchfield,
	start,
	page_len,
	filters,
):
	"""
	Re-Installation picker:
	Show ALL items currently marked Installed on the selected Vehicle.

	Important:
	- No warehouse condition.
	- No custom_is_locked condition.
	- No cross-job condition.
	- The same physical item already installed on this vehicle is intentionally allowed.
	"""
	filters = filters or {}

	vehicle_number = (
		(filters.get("vehicle_number") or "")
		.replace(" ", "")
		.upper()
	)
	customer = filters.get("customer")

	if not vehicle_number:
		return []

	vehicle_filters = {"license_plate": vehicle_number}

	if customer:
		vehicle_filters["custom_customer"] = customer

	vehicle_name = frappe.db.get_value(
		"Vehicle",
		vehicle_filters,
		"name",
	)

	if not vehicle_name:
		return []

	# Fetch directly from Vehicle Item so every Installed row is available.
	vehicle_items = frappe.get_all(
		"Vehicle Item",
		filters={
			"parent": vehicle_name,
			"parenttype": "Vehicle",
			"status": "Installed",
		},
		fields=["item"],
		order_by="idx asc",
	)

	item_codes = [
		row.item
		for row in vehicle_items
		if row.item
	]

	if not item_codes:
		return []

	txt = (txt or "").strip()

	item_details = frappe.get_all(
		"Item",
		filters={
			"name": ["in", item_codes],
		},
		fields=["name", "item_name"],
	)

	item_map = {
		row.name: row.item_name or row.name
		for row in item_details
	}

	results = []

	for item_code in item_codes:
		item_name = item_map.get(item_code, item_code)

		if txt:
			search_text = txt.lower()

			if (
				search_text not in item_code.lower()
				and search_text not in item_name.lower()
			):
				continue

		results.append([
			item_code,
			item_name,
		])

	# Preserve Vehicle child-table order and respect Frappe paging.
	start = int(start or 0)
	page_len = int(page_len or 20)

	return results[start:start + page_len]


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def get_removable_items(doctype, txt, searchfield, start, page_len, filters):
    """Items eligible for Removal: in customer warehouse AND installed on the vehicle."""
    warehouse = filters.get("warehouse") if filters else None
    vehicle_number = filters.get("vehicle_number") if filters else None
    customer = filters.get("customer") if filters else None

    if not warehouse:
        return []

    txt_filter = f"%{txt}%" if txt else "%"
    base_params = {"warehouse": warehouse, "txt": txt_filter, "start": start, "page_len": page_len}

    if vehicle_number and customer:
        vehicle_name = frappe.db.get_value(
            "Vehicle",
            {"license_plate": vehicle_number, "custom_customer": customer},
            "name",
        )
        if vehicle_name:
            return frappe.db.sql(
                """
                SELECT DISTINCT i.name, i.item_name
                FROM `tabItem` i
                INNER JOIN `tabBin` b ON b.item_code = i.name
                INNER JOIN `tabVehicle Item` vi
                    ON vi.item = i.name
                    AND vi.parent = %(vehicle)s
                    AND vi.status = 'Installed'
                WHERE b.warehouse = %(warehouse)s
                  AND b.actual_qty > 0
                  AND i.disabled = 0
                  AND (i.name LIKE %(txt)s OR i.item_name LIKE %(txt)s)
                ORDER BY i.item_name
                LIMIT %(start)s, %(page_len)s
                """,
                {**base_params, "vehicle": vehicle_name},
            )

    # Fallback: no vehicle match, just show warehouse items
    return frappe.db.sql(
        """
        SELECT i.name, i.item_name
        FROM `tabItem` i
        INNER JOIN `tabBin` b ON b.item_code = i.name
        WHERE b.warehouse = %(warehouse)s
          AND b.actual_qty > 0
          AND i.disabled = 0
          AND (i.name LIKE %(txt)s OR i.item_name LIKE %(txt)s)
        ORDER BY i.item_name
        LIMIT %(start)s, %(page_len)s
        """,
        base_params,
    )


@frappe.whitelist()
def check_item_available(item, current_job=None):
	"""Return the job name if the item is already installed in another active job, else None."""
	installed_in = frappe.get_all(
		"Job Item",
		filters={"item": item, "installed_or_removed": "Installed"},
		pluck="parent",
	)

	for job_name in installed_in:
		if job_name == current_job:
			continue
		if frappe.db.get_value("Job", job_name, "status") == "Cancelled":
			continue
		return job_name
	return None


# Job Actions

@frappe.whitelist(methods=["POST"])
def job_action(job: str, action: str, comment: str | None = None, comment_field: str | None = None, hold_until_date: str | None = None, branch: str | None = None):
	"""Handle Job status transitions. Called from job.js and mobile API."""
	doc        = frappe.get_doc("Job", job)
	doc.check_permission("read")
	roles      = frappe.get_roles()
	is_support = "Support Team" in roles
	is_tech    = "Technician"   in roles
	msg        = ""

	if action == "done":
		if doc.status != "In Progress":
			frappe.throw("Job must be In Progress to mark as Done.")
		if not (is_support or is_tech):
			frappe.throw("Permission denied.")
		if not comment:
			frappe.throw("Comment is required.")
		if not doc.job_images:
			frappe.throw("At least one image is required before marking the job as Done.")
		if doc.task_type == "Swap":
			if not (doc.new_vehicle_number or "").strip():
				frappe.throw("New Vehicle Number is mandatory before marking a Swap job as Done.")
			if not doc.swap_type:
				frappe.throw("New Vehicle Type is mandatory before marking a Swap job as Done.")
			if not (doc.swap_make or "").strip():
				frappe.throw("New Vehicle Make is mandatory before marking a Swap job as Done.")
			if not (doc.swap_model or "").strip():
				frappe.throw("New Vehicle Model is mandatory before marking a Swap job as Done.")
			if not doc.items:
				frappe.throw("At least one item must be installed on the new vehicle in a Swap job.")
			doc._validate_installation_job_requirements()
		doc.done_comment                = comment
		doc.status                      = "In Review"
		doc.completed_by_technician     = frappe.session.user
		doc.completed_on_technician     = now()
		doc.in_review_date              = frappe.utils.today()
		msg = "Job marked as In Review."

	elif action == "hold":
		if doc.status not in ("Pending", "In Progress"):
			frappe.throw("Job must be Pending or In Progress to put On Hold.")
		if not (is_support or is_tech):
			frappe.throw("Permission denied.")
		if not comment:
			frappe.throw("Hold comment is required.")
		held_at = now_datetime()
		if not hold_until_date:
			doc.hold_until = add_to_date(held_at, hours=24)
		else:
			doc.hold_until = get_datetime(hold_until_date)
			if doc.hold_until <= held_at:
				frappe.throw("Hold Until Date & Time must be in the future.")
		doc.hold_comment = comment
		doc.status = "On Hold"
		msg = f"Job put on hold until {frappe.format_value(doc.hold_until, {'fieldtype': 'Datetime'})}."

	elif action == "reopen":
		if doc.status != "On Hold":
			frappe.throw("Job must be On Hold to Reopen.")
		if not (is_support or is_tech):
			frappe.throw("Permission denied.")
		doc.status = "Pending"
		doc.hold_until = None
		msg = "Job reopened to Pending."

	elif action in ("complete", "complete_direct"):
		if doc.status not in ("Pending", "In Progress", "In Review"):
			frappe.throw(frappe._("Job must be Pending, In Progress or In Review to complete."))
		if not is_support:
			frappe.throw("Only Support Team can complete a job.")
		doc._validate_installation_job_requirements()
		if not (comment or "").strip():
			frappe.throw("Completion comment is required.")
		doc.completion_comment = comment
		doc.status                  = "Completed"
		doc.completed_by_support    = frappe.session.user
		doc.completed_on_support    = now()
		doc.complete_date           = frappe.utils.today()
		msg = "Job completed."
		if branch:
			doc.flags.selected_branch = branch

	elif action == "mark_pending":
		if doc.status != "In Review":
			frappe.throw("Job must be In Review to mark as Pending.")
		if not is_support:
			frappe.throw("Only Support Team can send a job back to Pending.")
		doc.status = "Pending"
		doc.hold_until = None
		msg = "Job marked as Pending."

	elif action == "cancel":
		if doc.status in ("Completed", "Cancelled"):
			frappe.throw("Job is already finalised.")
		if not is_support:
			frappe.throw("Only Support Team can cancel a job.")
		doc.status = "Cancelled"
		msg = "Job cancelled."
		doc.cancelled_by = frappe.session.user
		doc.cancelled_on = now()

	else:
		frappe.throw(f"Unknown action: {action}")

	doc.flags.updated_from_job_document = 1
	doc.save(ignore_permissions=True)
	return {"msg": msg, "job_status": doc.status, "hold_until": doc.hold_until}


@frappe.whitelist(methods=["POST"])
def validate_installation_requirements(job: str):
	doc = frappe.get_doc("Job", job)
	doc.check_permission("read")
	doc._validate_installation_job_requirements()
	return {"status": "ok"}


@frappe.whitelist()
def add_in_customer_row(job: str, comment: str | None = None):
	doc = frappe.get_doc("Job", job)
	if not doc.customer:
		frappe.throw("Customer is required in Job")

	doc._update_customer_component_price()
	return {
		"status": True,
		"message": "Customer component price updated successfully"
	}


def set_progress_jobs_to_pending():
	four_hours_ago = add_to_date(now_datetime(), hours=-4)

	jobs = frappe.get_all(
		"Job",
		filters={
			"status": "In Progress",
			"modified": ["<=", four_hours_ago],
		},
		fields=["name", "modified"],
	)

	for job in jobs:
		last_message = frappe.db.get_value(
			"Job Message",
			{"job": job.name},
			"creation",
			order_by="creation desc",
		)

		if last_message and last_message > four_hours_ago:
			continue

		frappe.db.set_value(
			"Job",
			job.name,
			"status",
			"Pending",
		)


def reopen_expired_held_jobs():
	"""Reopen jobs whose configured hold period has elapsed."""
	expired_jobs = frappe.get_all(
		"Job",
		filters={"status": "On Hold", "hold_until": ["<=", now_datetime()]},
		fields=["name", "task","status"],
	)
	for job in expired_jobs:
		# This is a status-only transition. Avoid re-validating old Jobs, whose
		# vehicle master data may have changed since the Job was originally created.
		frappe.db.set_value(
			"Job", job.name, {"status": "Pending", "hold_until": None}, update_modified=False
		)
		job=frappe.db.set_value(
			"Task Job", {"job": job.name}, "status", "Pending", update_modified=False
		)

	return len(expired_jobs)
