"""Resolve public type-specific Item fields from DocField metadata."""

import ast
import re

import frappe


_EQUALITY = re.compile(r'''eval:\s*doc\.custom_item_type\s*==\s*(["'])(.*?)\1\s*''')
_IN_LIST = re.compile(r'eval:\s*in_list\(\s*(\[.*\])\s*,\s*doc\.custom_item_type\s*\)\s*')
_VALUE_TYPES = {'Data', 'Select', 'Date', 'Datetime', 'Link', 'Int', 'Float', 'Check'}


def get_type_fields(item_types: set[str]) -> dict[str, list[str]]:
    """Read simple type conditions without evaluating JavaScript expressions."""
    result = {item_type: [] for item_type in item_types}
    for field in frappe.get_meta('Item').fields:
        if (field.fieldtype not in _VALUE_TYPES or field.get('permlevel') or field.get('hidden')
                or not field.fieldname.startswith('custom_')):
            continue
        types = _condition_types(field.get('depends_on') or '')
        for item_type in item_types:
            if item_type.casefold() in types:
                result[item_type].append(field.fieldname)
    return result


def _condition_types(condition: str) -> set[str]:
    equality = _EQUALITY.fullmatch(condition)
    if equality:
        return {equality.group(2).casefold()}
    membership = _IN_LIST.fullmatch(condition)
    if not membership:
        return set()
    try:
        values = ast.literal_eval(membership.group(1))
    except (ValueError, SyntaxError):
        return set()
    if not isinstance(values, list) or not all(isinstance(value, str) for value in values):
        return set()
    return {value.casefold() for value in values}
