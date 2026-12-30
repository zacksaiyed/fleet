---
name: fleet-desk
description: Use for Fleet Desk forms, list views, JS bundles, reports, printers, dashboards, UI state, translations and Frappe client-to-controller changes.
---

# Trace Fleet Desk behavior

Start at [workflows](../../../docs/engineering/workflows.md). Find the registration in fleet/hooks.py, standard ERPNext form behavior, Fleet form or list handler, JSON and document event. Distinguish bundle sources from generated assets.

- Use frappe.ui.form.on, frm.set_value, field properties, queries, translated labels and existing dialogs. Preserve keyboard operation, focus and accessible errors. Render untrusted values as text. Never rely on hidden inputs or a disabled button for permission or money checks.
- Await dependent calls. Handle stale responses after selection changes, repeated refresh, empty results and rejected saves. Avoid duplicate buttons, whole-document reloads and replacing unsaved rows without cause.
- Example — Sales Order advance refresh must preserve manual lines and calculated pricing keys. Run `node --test fleet/tests/test_sales_order_advance_refresh.js` from the repo. Validate equivalent API-only behavior on an isolated site.
- For reports, compare query, declared roles, document and field visibility, exports, print HTML and empty ranges. Account summaries must respect the standard receivables report. Check rendered content for private data.
- Run node --check on touched plain scripts and the [build and role checks](../../../docs/engineering/operations.md) when applicable. Compare request counts over repeated refreshes and confirm mobile layouts, denied users and translations.

Consult [Frappe Form API](https://docs.frappe.io/framework/user/en/api/form) and [hooks](https://docs.frappe.io/framework/user/en/python-api/hooks).
