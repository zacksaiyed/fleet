"""Build Item Group cards from authorized vehicle and job rows."""

import frappe

from fleet.custom_py.accessory_units import SERIES


def _item_metadata(codes):
	from fleet.v3.inventory_v3 import _inventory_group_name

	if not codes:
		return {}
	# Only references already authorized by the job or vehicle lookup.
	masters = frappe.get_all(
		"Item",
		filters={"name": ["in", sorted(codes)]},
		fields=["name", "item_group", "custom_item_type", "custom_sim_type", "custom_linked_device"],
	)
	metadata = {}
	for master in masters:
		group = master.item_group or master.custom_item_type
		info = {"item_group": group}
		if master.custom_item_type in SERIES:
			info["technician_return_only"] = True
		if group == "SIM":
			info["custom_sim_type"] = master.custom_sim_type
			info["custom_linked_device"] = (
				master.custom_linked_device if master.custom_sim_type == "IOT" else None
			)
			info["inventory_group"] = _inventory_group_name(frappe._dict(item_type=group, **info))
		metadata[master.name] = info
	return metadata


def _by_item_group(groups):
	result = {}
	for group in groups:
		for row in group["items"]:
			label = row.get("item_group") or group.get("item_type") or "Uncategorized"
			target = result.setdefault(
				label,
				{
					"item_type": label,
					"icon": group.get("icon"),
					"total_qty": 0,
					"items": [],
				},
			)
			target["items"].append(row)
			target["total_qty"] += 1
	return _group_sim_items(list(result.values()))


def vehicle_asset_groups(groups):
	rows = [row for group in groups for row in group["items"]]
	metadata = _item_metadata({row["item_code"] for row in rows if row.get("item_code")})
	for row in rows:
		row.update(metadata.get(row.get("item_code"), {}))
	return _by_item_group(groups)


def enrich_job_items(job: dict) -> None:
	groups = job["item_installed_removed"]
	rows = [row for group in groups for row in group["items"]]
	rows.extend(job["removal_items"])
	rows.extend(job["swap_items"])
	rows.extend(job["old_asset"])
	codes = {row.get("item_code") or row.get("item") or row.get("items") for row in rows}
	for row in job["replaced_items"]:
		codes.update((row.get("old_asset"), row.get("new_asset")))
	codes.discard(None)
	codes.discard("")
	metadata = _item_metadata(codes)
	for row in rows:
		code = row.get("item_code") or row.get("item") or row.get("items")
		row.update(metadata.get(code, {}))
	for row in job["replaced_items"]:
		for field in ("old_asset", "new_asset"):
			if row.get(field) in metadata:
				row[field + "_details"] = dict(metadata[row[field]])

	job["item_installed_removed"] = _by_item_group(groups)
	for field in ("old_asset", "swap_items", "removal_items"):
		job[field + "_groups"] = _flat_groups(job[field])
	# A Checkup row describes a pair. Count it once under the original unit.
	job["replaced_items_groups"] = _flat_groups(
		[
			{
				**row,
				**row.get("old_asset_details", {}),
				"item_code": row["old_asset"],
				"serial_no": row.get("old_serial_no"),
			}
			for row in job["replaced_items"]
		]
	)


def _flat_groups(rows):
	return _by_item_group([{"item_type": row.get("item_type"), "items": [row]} for row in rows])


def _group_sim_items(groups: list[dict]) -> list[dict]:
	result = []
	sim_groups = {}
	for group in groups:
		if group["item_type"] != "SIM":
			result.append(group)
			continue
		for row in group["items"]:
			label = row.get("inventory_group", "SIM (Unspecified)")
			if label not in sim_groups:
				sim_groups[label] = {
					"item_type": label,
					"icon": group["icon"],
					"total_qty": 0,
					"items": [],
				}
			sim_groups[label]["items"].append(row)
			sim_groups[label]["total_qty"] += 1

	iot_groups = []
	for label in sorted(sim_groups):
		if label.startswith("SIM IOT"):
			iot_groups.append(sim_groups[label])
		else:
			result.append(sim_groups[label])
	if iot_groups:
		result.append(
			{
				"item_type": "SIM IOT",
				"icon": iot_groups[0]["icon"],
				"total_qty": sum(group["total_qty"] for group in iot_groups),
				"groups": iot_groups,
			}
		)
	return result
