"""Build the Technician job response after checking employee assignment."""

import frappe

from fleet.v3.item_fields import get_type_fields


JOB_FIELDS = [
    'name', 'title', 'status', 'task_type', 'task', 'vehicle_number', 'customer',
    'make', 'model', 'color', 'type', 'date', 'done_comment', 'hold_comment',
    'completion_comment', 'technician_name', 'is_chargeable', 'chargeable_reason',
    'chargeable_reason_description', 'unread_count_tech', 'unread_count_support',
    'new_vehicle_number', 'swap_type', 'swap_make', 'swap_model', 'swap_color',
]


def get_job_response(job: str, employee: str) -> dict | None:
    details = frappe.db.get_value(
        'Job', {'name': job, 'assigned_technician': employee}, JOB_FIELDS, as_dict=True,
    )
    if not details:
        return None

    items = _child_rows('Job Item', job, [
        'name', 'item', 'serial_no', 'item_name', 'item_type', 'brand', 'installed_or_removed',
        'replace_against', 'replace_against_serial_no', 'destination', 'removal_reason', 'is_chargeable',
        'chargeable_reason', 'chargeable_reason_description',
    ])
    swaps = _child_rows('Swap Items', job, ['item_name', 'item_type', 'items', 'brand', 'source', 'serial_no'])
    removals = _child_rows('Removal Items', job, [
        'name', 'item', 'serial_no', 'item_name', 'item_type', 'brand', 'destination', 'warehouse', 'removal_reason',
    ])
    if details.task_type == 'Removal':
        reasons = {row.item: row.removal_reason for row in items if row.removal_reason}
        for row in removals:
            row.removal_reason = (row.removal_reason or reasons.get(row.item)) if row.destination == 'Customer' else None

    response = dict(details)
    response.pop('new_vehicle_number')
    for field in ('is_chargeable', 'chargeable_reason', 'chargeable_reason_description'):
        response.pop(field)
    response.update({
        'date': str(details.date or ''),
        'vehicle_type': details.type,
        'available_actions': {'Pending': ['hold'], 'In Progress': ['done'], 'On Hold': ['reopen']}.get(details.status, []),
        'allowed_directions': _allowed_directions(details.task_type),
        'unread_count_tech': details.unread_count_tech or 0,
        'unread_count_support': details.unread_count_support or 0,
        'item_installed_removed': [] if details.task_type == 'Checkup' else _item_groups(details, items, swaps, removals),
        'removal_items': removals,
        'job_images': _child_rows('Job Image', job, ['name', 'image']),
        'swap_vehicle_number': details.new_vehicle_number,
        'swap_items': swaps,
        'replaced_items': _replacements(items) if details.task_type == 'Checkup' else [],
        'old_asset': _old_assets(details.vehicle_number, items) if details.task_type == 'Checkup' else [],
    })
    if details.task_type == 'Re-Installation':
        response.update({
            'is_chargeable': 1 if details.is_chargeable else 0,
            'chargeable_reason': details.chargeable_reason or '',
            'chargeable_reason_description': details.chargeable_reason_description or '',
        })
    return response


def _child_rows(doctype: str, job: str, fields: list[str]) -> list[dict]:
    # The caller has checked that this job belongs to the current employee.
    return frappe.get_all(
        doctype, filters={'parent': job, 'parenttype': 'Job'}, fields=fields, order_by='idx asc',
    )


def _allowed_directions(task_type: str) -> list[str]:
    if task_type in ('Installation', 'Accessory', 'Re-Installation'):
        return ['Installed']
    if task_type == 'Removal':
        return ['Removed']
    return ['Installed', 'Removed']


def _item_groups(details: dict, items: list[dict], swaps: list[dict], removals: list[dict]) -> list[dict]:
    icons = dict(frappe.get_all('Item Type', fields=['name', 'icon'], as_list=True))
    codes = {row.item for row in items if row.item}
    extra_fields = get_type_fields({row.item_type for row in items if row.item_type})
    selected_fields = sorted({field for fields in extra_fields.values() for field in fields})
    masters = frappe.get_all(
        'Item', filters={'name': ['in', sorted(codes)]}, fields=['name', *selected_fields],
    ) if codes else []
    masters = {row.name: row for row in masters}
    swap_codes = {(str(row.get('items')).strip(), row.get('serial_no') or None) for row in swaps if row.get('items')}
    destinations = {(row.item, row.get('serial_no') or None): row.destination for row in reversed(removals)}
    groups = {}
    for row in items:
        label = row.item_type or 'Uncategorized'
        group = groups.setdefault(label, {'item_type': label, 'icon': icons.get(label), 'total_qty': 0, 'items': []})
        destination = 'new vehicle' if row.item and (str(row.item).strip(), row.get('serial_no') or None) in swap_codes else 'my assets'
        if details.task_type == 'Removal':
            destination = destinations.get((row.item, row.get('serial_no') or None)) or row.destination or destination
        replacement = row.replace_against
        item = {
            'name': row.name, 'item_code': row.item, 'item_name': row.item_name, 'brand': row.brand,
            **({'serial_no': row.serial_no} if row.get('serial_no') else {}),
            'installed_or_removed': row.installed_or_removed, 'destination': destination,
            'replace_against': replacement, 'replace_item': replacement,
            'is_chargeable': row.is_chargeable or 0,
            'chargeable_reason': row.chargeable_reason,
            'chargeable_reason_description': row.chargeable_reason_description,
            'removal_reason': row.removal_reason if details.task_type == 'Removal' and destination == 'Customer' else None,
        }
        for field in extra_fields.get(label, []):
            item[field] = masters.get(row.item, {}).get(field)
        group['items'].append(item)
        group['total_qty'] += 1
    return list(groups.values())


def _replacements(items: list[dict]) -> list[dict]:
    return [{
        'old_asset': row.replace_against or '', 'new_asset': row.item or '',
        **({'new_serial_no': row.serial_no} if row.get('serial_no') else {}),
        **({'old_serial_no': row.replace_against_serial_no} if row.get('replace_against_serial_no') else {}),
        'item_type': row.item_type or '', 'ischargeable': 1 if row.is_chargeable else 0,
        'chargeable_reason': row.chargeable_reason or '',
        'reason_description': row.chargeable_reason_description or '',
    } for row in items if row.installed_or_removed == 'Installed' and row.replace_against]


def _old_assets(vehicle_number: str | None, items: list[dict]) -> list[dict]:
    vehicle = (vehicle_number or '').replace(' ', '').upper().strip()
    if not vehicle:
        return []
    touched = {row.item for row in items if row.item} | {row.replace_against for row in items if row.replace_against}
    touched_serials = {row.get('serial_no') for row in items}
    assets = frappe.get_all(
        'Vehicle Item', filters={'parent': vehicle, 'status': 'Installed'}, fields=['item', 'item_type', 'serial_no'],
    )
    codes = {row.item for row in assets if row.item and not row.item_type}
    types = dict(frappe.get_all(
        'Item', filters={'name': ['in', sorted(codes)]}, fields=['name', 'custom_item_type'], as_list=True,
    )) if codes else {}
    return [{'item': row.item, **({'serial_no': row.serial_no} if row.get('serial_no') else {}), 'item_type': row.item_type or types.get(row.item) or ''}
            for row in assets if row.item and (row.serial_no not in touched_serials if row.get('serial_no') else row.item not in touched)]
