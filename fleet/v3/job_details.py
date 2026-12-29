"""Add inventory SIM classifications to an already authorized job response."""

import frappe


def enrich_job_items(job: dict) -> None:
    from fleet.v3.inventory_v3 import _inventory_group_name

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
    # The job endpoint has checked assignment before exposing these item references.
    masters = frappe.get_all(
        "Item", filters={"name": ["in", sorted(codes)]},
        fields=["name", "custom_item_type", "custom_sim_type", "custom_linked_device"],
    ) if codes else []
    metadata = {}
    for master in masters:
        if master.custom_item_type != "SIM":
            continue
        classification = {
            "custom_sim_type": master.custom_sim_type,
            "custom_linked_device": master.custom_linked_device if master.custom_sim_type == "IOT" else None,
        }
        label = _inventory_group_name(frappe._dict(item_type="SIM", **classification))
        metadata[master.name] = {**classification, "inventory_group": label}

    for row in rows:
        code = row.get("item_code") or row.get("item") or row.get("items")
        row.update(metadata.get(code, {}))
    for row in job["replaced_items"]:
        for field in ("old_asset", "new_asset"):
            if row.get(field) in metadata:
                row[field + "_details"] = dict(metadata[row[field]])

    job["item_installed_removed"] = _group_sim_items(groups)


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
                    "item_type": label, "icon": group["icon"], "total_qty": 0, "items": [],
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
        result.append({
            "item_type": "SIM IOT", "icon": iot_groups[0]["icon"],
            "total_qty": sum(group["total_qty"] for group in iot_groups), "groups": iot_groups,
        })
    return result
