# Copyright (c) 2026, XBarq Technologies and contributors
# For license information, please see license.txt

import csv
import json
from datetime import date, datetime
from io import StringIO

import frappe
from frappe.model.document import Document


FIELD_ALIASES = {
	"vehicle": {
		"vehicle",
		"vehicle no",
		"vehicle number",
		"vehicle_number",
		"vehicle_no",
		"license plate",
		"license_plate",
		"plate",
		"plate no",
		"plate_no",
	},
	"customer": {
		"customer id",
		"customer_id",
		"customer",
		"customer name",
		"customer_name",
		"client",
		"party",
	},
	"item": {
		"item",
		"item code",
		"item_code",
		"gps item",
		"gps_item",
		"gps",
		"sim",
		"sim item",
		"sim_item",
		"vehicle item",
		"vehicle_item",
	},
	"last_activity_date": {
		"last activity date",
		"last_activity_date",
		"last activity",
		"last_activity",
		"activity date",
		"activity_date",
		"date",
	},
}


class VehicleActivities(Document):
	def validate(self):
		if self.is_bulk:
			self.customer = None
			self.customer_name = None
		elif not self.customer:
			frappe.throw(frappe._("Select a Customer or enable Is Bulk."))

	def after_insert(self):
		if not getattr(self.flags, "in_background_job", False):
			frappe.enqueue(
				"fleet.fleet.doctype.vehicle_activities.vehicle_activities.run_import_in_background",
				queue="default",
				doc_name=self.name,
				now=frappe.flags.in_test,
				enqueue_after_commit=True
			)

	def on_update(self):
		if not getattr(self.flags, "in_background_job", False):
			doc_before_save = self.get_doc_before_save()
			if doc_before_save and self.upload_file != doc_before_save.upload_file:
				frappe.enqueue(
					"fleet.fleet.doctype.vehicle_activities.vehicle_activities.run_import_in_background",
					queue="default",
					doc_name=self.name,
					now=frappe.flags.in_test,
					enqueue_after_commit=True
				)

	def on_trash(self):
		frappe.db.delete("Vehicle Activity Details", {"vehicle_activity": self.name})

	def _should_import_csv(self):
		# Always re-import if a file is uploaded so that any system changes (like newly added
		# vehicles or installed items) are immediately reflected upon saving.
		return bool(self.upload_file)

	def import_activity_csv(self):
		self.flags.parsed_activities = []
		self.set("vehicle_activity_error_details", [])
		self.flags.sync_activity_detail_docs = True

		try:
			rows = self._read_csv_rows()
		except Exception as exc:
			self._add_error("Data error", str(exc), {"upload_file": self.upload_file})
			return

		if not rows:
			self._add_error("Data error", "CSV file has no data rows.", {"upload_file": self.upload_file})
			return

		headers = self._normalize_headers(rows[0])
		field_map, missing_headers = self._get_field_map(headers)
		if missing_headers:
			self._add_error(
				"Data error",
				"Missing required CSV column(s): " + ", ".join(missing_headers),
				{"headers": rows[0]},
			)
			return

		csv_vehicles = set()
		for row_number, row in enumerate(rows[1:], start=2):
			row_dict = self._row_to_dict(headers, row)
			if not any(row_dict.values()):
				continue

			result = self._validate_activity_row(row_dict, field_map, row_number)
			if result.get("skip"):
				continue
			if result.get("vehicle"):
				csv_vehicles.add(result["vehicle"])

			if result.get("error"):
				self._add_error(result["type"], result["error"], result["meta"])
				continue

			self.flags.parsed_activities.append(result["activity"])

		self._add_missing_vehicles(csv_vehicles)

	def _read_csv_rows(self):
		file_doc = self._get_upload_file_doc()
		content = file_doc.get_content()
		if (file_doc.file_name or "").lower().endswith(".xlsx"):
			from frappe.utils.xlsxutils import read_xlsx_file_from_attached_file

			rows = read_xlsx_file_from_attached_file(fcontent=content, read_only=True)
			for row in rows:
				for index, cell in enumerate(row):
					if isinstance(cell, datetime):
						cell = cell.date()
					row[index] = str(cell).strip() if cell is not None else ""
			return rows
		if isinstance(content, bytes):
			for encoding in ("utf-8-sig", "utf-8", "windows-1252"):
				try:
					content = content.decode(encoding)
					break
				except UnicodeDecodeError:
					continue
			else:
				frappe.throw("Unable to decode CSV file. Please upload UTF-8 CSV.")

		if not (file_doc.file_name or self.upload_file or "").lower().endswith(".csv"):
			frappe.throw("Please upload a CSV or XLSX file.")

		reader = csv.reader(StringIO(content))
		return [[(cell or "").strip() for cell in row] for row in reader]

	def _get_upload_file_doc(self):
		file_name = None
		if frappe.db.exists("File", self.upload_file):
			file_name = self.upload_file
		else:
			file_name = frappe.db.get_value("File", {"file_url": self.upload_file}, "name")

		if not file_name:
			frappe.throw(f"Attached file not found: {self.upload_file}")

		return frappe.get_doc("File", file_name)

	def _normalize_headers(self, row):
		return [self._normalize_key(value) for value in row]

	def _get_field_map(self, headers):
		field_map = {}
		required_fields = ("vehicle", "item", "last_activity_date")

		for target_field, aliases in FIELD_ALIASES.items():
			for index, header in enumerate(headers):
				if header in {self._normalize_key(alias) for alias in aliases}:
					field_map[target_field] = index
					break

		missing_headers = [field for field in required_fields if field not in field_map]
		return field_map, missing_headers

	def _row_to_dict(self, headers, row):
		row = list(row)
		if len(row) < len(headers):
			row.extend([""] * (len(headers) - len(row)))

		return {
			header: row[index].strip() if index < len(row) and row[index] else ""
			for index, header in enumerate(headers)
			if header
		}

	def _validate_activity_row(self, row_dict, field_map, row_number):
		raw_vehicle = self._get_value(row_dict, field_map, "vehicle")
		raw_customer = self._get_value(row_dict, field_map, "customer")
		if not self.is_bulk and self.customer:
			vehicle = self._get_vehicle(raw_vehicle) if raw_vehicle else None
			owner = frappe.db.get_value("Vehicle", vehicle, "custom_customer") if vehicle else None
			row_customer = self._get_customer(raw_customer) if raw_customer else None
			# Vehicle ownership takes precedence so mismatched customer cells remain visible errors.
			if (owner and owner != self.customer) or (not owner and row_customer and row_customer != self.customer):
				return {"skip": True}
		raw_item = self._get_value(row_dict, field_map, "item")
		raw_activity_date = self._get_value(row_dict, field_map, "last_activity_date")

		meta = {"row": row_number, "data": row_dict}
		missing = []
		if not raw_vehicle:
			missing.append("vehicle")
		if not raw_item:
			missing.append("item")
		if not raw_activity_date:
			missing.append("last_activity_date")

		if missing:
			return {
				"type": "Data error",
				"error": "Missing required value(s): " + ", ".join(missing),
				"meta": meta,
			}

		vehicle = self._get_vehicle(raw_vehicle)
		if not vehicle:
			return self._row_error(f"Vehicle not found: {raw_vehicle}", meta, vehicle=raw_vehicle)

		item = self._get_item(raw_item)
		if not item:
			return self._row_error(f"Item not found: {raw_item}", meta, vehicle=vehicle, item=raw_item)
		vehicle_customer = frappe.db.get_value("Vehicle", vehicle, "custom_customer")
		if self.customer and self.customer != vehicle_customer:
			return self._row_error("Vehicle does not belong to the selected customer.", meta, vehicle=vehicle)

		activity_date = self._parse_date(raw_activity_date)
		if not activity_date:
			return self._row_error(
				f"Invalid last activity date: {raw_activity_date}",
				meta,
				vehicle=vehicle,
				last_activity_date=raw_activity_date,
			)

		# 1. Billing Month Check
		if self.billing_month:
			billing_month_val = self._parse_date(self.billing_month)
			if billing_month_val:
				if (activity_date.year != billing_month_val.year) or (activity_date.month != billing_month_val.month):
					return self._row_error(
						f"Activity date {raw_activity_date} does not match billing month {self.billing_month}.",
						meta,
						vehicle=vehicle,
						item=item,
					)

		from fleet.custom_py.device_classification_logs import is_subscription_device
		gps_item = item if is_subscription_device(item) else None
		from fleet.fleet.doctype.vehicle_activity_details.vehicle_activity_details import validate_sim_activity

		try:
			from fleet.custom_py.gps_activity_import import resolve_activity_sim

			item = resolve_activity_sim(vehicle, item, activity_date)
			validate_sim_activity(vehicle, item, activity_date)
		except frappe.ValidationError as exc:
			return self._row_error(str(exc), meta, vehicle=vehicle, item=item)

		vehicle_customer = frappe.db.get_value("Vehicle", vehicle, "custom_customer")
		customer = self._get_customer(raw_customer) if raw_customer else (self.customer or vehicle_customer)

		if raw_customer and not customer:
			return self._row_error(f"Customer not found: {raw_customer}", meta, vehicle=vehicle, customer=raw_customer)
		if not customer:
			return self._row_error("Customer missing on CSV row and Vehicle master.", meta, vehicle=vehicle)
		if vehicle_customer and customer != vehicle_customer:
			return self._row_error(
				f"Customer mismatch. Vehicle belongs to {vehicle_customer}.",
				meta,
				vehicle=vehicle,
				customer=customer,
				vehicle_customer=vehicle_customer,
			)

		return {
			"vehicle": vehicle,
			"activity": {
				"customer": customer,
				"vehicle": vehicle,
				"last_activity_date": activity_date,
				"item": item,
				"gps_item": gps_item,
			}
		}

	def _add_missing_vehicles(self, csv_vehicles):
		sim_vehicles = frappe.db.sql(
			"""SELECT DISTINCT detail.parent FROM `tabVehicle Item` detail
			   JOIN `tabItem` item ON item.name = detail.item
			   WHERE detail.status = 'Installed' AND item.custom_item_type = 'SIM'""",
			pluck=True,
		)
		sim_vehicles = set(sim_vehicles)
		filters = {}
		if self.customer:
			filters["custom_customer"] = self.customer
		else:
			customers = frappe.get_all(
				"Vehicle", filters={"name": ["in", list(csv_vehicles)]}, pluck="custom_customer"
			) if csv_vehicles else []
			if not customers:
				return
			filters["custom_customer"] = ["in", list(set(customers))]
		for vehicle in frappe.get_all(
			"Vehicle",
			filters=filters,
			fields=["name", "license_plate", "custom_customer"],
			order_by="name asc",
		):
			if vehicle.name not in sim_vehicles or vehicle.name in csv_vehicles:
				continue

			self._add_error(
				"Data not received",
				f"Vehicle not found in CSV: {vehicle.name}",
				{
					"vehicle": vehicle.name,
					"license_plate": vehicle.license_plate,
					"customer": vehicle.custom_customer,
				},
			)

	def _sync_activity_detail_docs(self):
		if not getattr(self.flags, "sync_activity_detail_docs", False):
			return

		self.flags.sync_activity_detail_docs = False

		# Get all existing Vehicle Activity Details for this document
		existing_docs = frappe.get_all(
			"Vehicle Activity Details",
			filters={"vehicle_activity": self.name},
			fields=["name", "vehicle", "customer", "item", "gps_item", "last_activity_date"]
		)

		# Map existing docs by a unique key tuple (vehicle, customer, item) -> (doc_name, last_activity_date)
		def get_key(doc):
			return (doc.get("vehicle"), doc.get("customer"), doc.get("item"), doc.get("gps_item"))

		existing_map = {get_key(d): (d.name, d.get("last_activity_date")) for d in existing_docs}
		keep_doc_names = set()
		activities = getattr(self.flags, "parsed_activities", [])
		from fleet.custom_py.gps_activity_import import find_saved_activity

		for vehicle in sorted({row["vehicle"] for row in activities if row.get("vehicle")}):
			frappe.db.get_value("Vehicle", vehicle, "name", for_update=True)

		# Match parsed activities against existing ones
		for row in activities:
			key = get_key(row)
			duplicate = find_saved_activity(row)
			if duplicate:
				keep_doc_names.add(duplicate)
				if key in existing_map:
					keep_doc_names.add(existing_map[key][0])
				continue

			if key in existing_map:
				# Already exists! Mark it to keep.
				doc_name, existing_date = existing_map[key]
				keep_doc_names.add(doc_name)

				# If the last_activity_date has changed, update it in-place!
				csv_date = row.get("last_activity_date")

				# Helper to normalize and compare dates
				def to_date_obj(val):
					if isinstance(val, datetime):
						return val.date()
					elif isinstance(val, date):
						return val
					elif isinstance(val, str):
						for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%m/%d/%Y", "%Y/%m/%d"):
							try:
								return datetime.strptime(val, fmt).date()
							except ValueError:
								continue
					return val

				if to_date_obj(csv_date) != to_date_obj(existing_date):
					detail = frappe.get_doc("Vehicle Activity Details", doc_name)
					detail.last_activity_date = csv_date
					detail.save(ignore_permissions=True)
			else:
				# New perfect row! Insert it.
				frappe.get_doc({
					"doctype": "Vehicle Activity Details",
					"customer": row.get("customer"),
					"vehicle": row.get("vehicle"),
					"last_activity_date": row.get("last_activity_date"),
					"item": row.get("item"),
					"gps_item": row.get("gps_item"),
					"vehicle_activity": self.name,
				}).insert(ignore_permissions=True)

		# Delete any existing docs that are no longer in the CSV
		for doc in existing_docs:
			if doc.name not in keep_doc_names:
				frappe.delete_doc("Vehicle Activity Details", doc.name, ignore_permissions=True)

	def _get_value(self, row_dict, field_map, fieldname):
		if fieldname not in field_map:
			return ""

		if fieldname == "customer" and row_dict.get("customer id"):
			return row_dict["customer id"].strip()

		for alias in FIELD_ALIASES.get(fieldname, set()):
			value = row_dict.get(self._normalize_key(alias))
			if value:
				return value.strip()

		return ""

	def _get_vehicle(self, value):
		normalized = (value or "").replace(" ", "").upper()
		return (
			frappe.db.exists("Vehicle", value)
			or frappe.db.exists("Vehicle", normalized)
			or frappe.db.get_value("Vehicle", {"license_plate": normalized}, "name")
			or frappe.db.get_value("Vehicle", {"license_plate": value}, "name")
		)

	def _get_customer(self, value):
		return (
			frappe.db.exists("Customer", value)
			or frappe.db.get_value("Customer", {"customer_name": value}, "name")
		)

	def _get_item(self, value):
		return (
			frappe.db.exists("Item", value)
			or frappe.db.get_value("Item", {"item_code": value}, "name")
		)

	def _parse_date(self, value):
		if isinstance(value, datetime):
			return value.date()
		if isinstance(value, date):
			return value

		value = (value or "").strip()
		if not value:
			return None

		for date_format in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%m/%d/%Y", "%Y/%m/%d"):
			try:
				return datetime.strptime(value, date_format).date()
			except ValueError:
				continue

		return None

	def _row_error(self, message, meta, **extra):
		meta.update(extra)
		result = {
			"type": "Data error",
			"error": message,
			"meta": meta,
		}
		if extra.get("vehicle") and frappe.db.exists("Vehicle", extra["vehicle"]):
			result["vehicle"] = extra["vehicle"]
		return result

	def _add_error(self, error_type, error, meta):
		self.append("vehicle_activity_error_details", {
			"type": error_type,
			"error": error,
			"vehicle_meta": json.dumps(meta, default=str),
		})

	def _normalize_key(self, value):
		return " ".join((value or "").strip().lower().replace("_", " ").split())


def run_import_in_background(doc_name):
	# Get the document
	doc = frappe.get_doc("Vehicle Activities", doc_name)
	doc.flags.in_background_job = True

	if doc.upload_file:
		doc.import_activity_csv()
	else:
		# If file is cleared
		doc.set("vehicle_activity_error_details", [])
		doc.flags.sync_activity_detail_docs = True
		doc.flags.parsed_activities = []

	# Save the document (updates the error details child table)
	doc.save(ignore_permissions=True)

	# Sync the detail documents
	doc._sync_activity_detail_docs()


@frappe.whitelist(methods=["GET"])
def download_errors(name: str):
	from frappe.utils.xlsxutils import build_xlsx_response

	doc = frappe.get_doc("Vehicle Activities", name)
	doc.check_permission("read")
	errors = doc.get("vehicle_activity_error_details") or []

	rows = [
		["Row Number", "Error Type", "Error Message", "Vehicle", "Customer", "Item", "Last Activity Date"]
	]

	for row in errors:
		row_num = ""
		veh = ""
		cust = ""
		itm = ""
		act_date = ""

		if row.vehicle_meta:
			try:
				meta = json.loads(row.vehicle_meta) if isinstance(row.vehicle_meta, str) else row.vehicle_meta
				if meta and meta.get("row") is not None:
					row_num = meta.get("row")
				data = meta.get("data") or meta if meta else {}
				veh = data.get("vehicle") or data.get("license_plate") or ""
				cust = data.get("customer") or ""
				itm = data.get("item") or ""
				act_date = data.get("last_activity_date") or ""
			except Exception:
				pass

		rows.append([
			row_num,
			row.type,
			row.error,
			veh,
			cust,
			itm,
			act_date
		])

	build_xlsx_response(rows, f"{name}_errors")



@frappe.whitelist(methods=["GET"])
def download_sim_activity_sheet(customer: str) -> None:
	from fleet.custom_py.vehicle_billing_report import download_report

	frappe.has_permission("Vehicle Activity Details", "export", throw=True)
	download_report(customer=customer)
