# Fleet source inventory

2026-12-30 · `b2b2d6e9daa4` working tree. [Traces and review](review.md) · [Working agreement](../../AGENTS.md).

Enumerated 540 Git-visible paths before onboarding. Parsed with Python AST and JSON decoder, counted web sources by extension. Python 346, JSON 115, .js 56, .html 3. Found 59 Python test files with 282 test functions. No Python or JSON parse errors.

## Schema and roles

38 DocTypes comprise 19 regular records, 16 child tables, 2 singles and 1 submittable record. Roles show declared read rows only. Check child access through parents, permission levels, Custom DocPerm, hooks, shares and User Permissions separately. Links omit dynamic targets. Follow the JSON links for required fields, indexes and write grants.

| DocType | Kind | Links | Children | Read roles |
|---|---|---|---|---|
| [Additional Charge](../../fleet/fleet/doctype/additional_charge/additional_charge.json) | child | Account, Currency, Item | – | – |
| [Billing Audit Log](../../fleet/fleet/doctype/billing_audit_log/billing_audit_log.json) | record | Billing Audit Log, DocType | – | System Manager |
| [Billing Subscription Rate](../../fleet/fleet/doctype/billing_subscription_rate/billing_subscription_rate.json) | record | Customer, Item Group | – | System Manager |
| [Customer Branch](../../fleet/fleet/doctype/customer_branch/customer_branch.json) | record | Customer | – | System Manager |
| [Customer Branch Details](../../fleet/fleet/doctype/customer_branch_details/customer_branch_details.json) | child | Customer Branch | – | – |
| [Customer Component Price](../../fleet/fleet/doctype/customer_component_price/customer_component_price.json) | child | Brand, Currency, Item Group, Item Model, Job, Vehicle | – | – |
| [Customer Component Price History](../../fleet/fleet/doctype/customer_component_price_history/customer_component_price_history.json) | record | Brand, Currency, Customer, Item Group, Item Model, User | – | System Manager |
| [Customer Subscription Rate](../../fleet/fleet/doctype/customer_subscription_rate/customer_subscription_rate.json) | child | Currency, Item Group | – | – |
| [Employee Designation Item](../../fleet/fleet/doctype/employee_designation_item/employee_designation_item.json) | child | Designation | – | – |
| [FCM Token](../../fleet/fleet/doctype/fcm_token/fcm_token.json) | record | User | – | System Manager |
| [Firebase Settings](../../fleet/fleet/doctype/firebase_settings/firebase_settings.json) | single | – | – | System Manager |
| [Fleet Billing Settings](../../fleet/fleet/doctype/fleet_billing_settings/fleet_billing_settings.json) | single | Currency | Customer Subscription Rate, Item Type Billing Rule | System Manager |
| [GPS Installation Status Log](../../fleet/fleet/doctype/gps_installation_status_log/gps_installation_status_log.json) | record | Customer, Item, Job, Vehicle | – | System Manager |
| [Item Model](../../fleet/fleet/doctype/item_model/item_model.json) | record | Brand, Currency, Item Group | – | System Manager |
| [Item Type](../../fleet/fleet/doctype/item_type/item_type.json) | record | – | – | Fleet Administrator, Fleet Manager, Support Team, System Manager, Technician |
| [Item Type Billing Rule](../../fleet/fleet/doctype/item_type_billing_rule/item_type_billing_rule.json) | child | Currency, Item Group | – | – |
| [Job](../../fleet/fleet/doctype/job/job.json) | record | Customer, Employee, Job Chargeable Reason, Task, Task Type, User, Vehicle Type, Warehouse | Job Image, Job Item, Removal Items, Swap Items | Fleet Administrator, Fleet Manager, Support Team, System Manager, Technician |
| [Job Chargeable Reason](../../fleet/fleet/doctype/job_chargeable_reason/job_chargeable_reason.json) | record | Task Type | – | System Manager |
| [Job Image](../../fleet/fleet/doctype/job_image/job_image.json) | child | – | – | – |
| [Job Item](../../fleet/fleet/doctype/job_item/job_item.json) | child | Brand, Item, Item Group, Job Chargeable Reason | – | – |
| [Job Message](../../fleet/fleet/doctype/job_message/job_message.json) | record | Job, User | – | Support Team, System Manager, Technician |
| [Material Transfer](../../fleet/fleet/doctype/material_transfer/material_transfer.json) | record | Company, Job, Stock Entry, User, Warehouse | Material Transfer Item | Fleet Administrator, Fleet Manager, Support Team, System Manager, Technician |
| [Material Transfer Item](../../fleet/fleet/doctype/material_transfer_item/material_transfer_item.json) | child | Brand, Item, Item Group, Warehouse | – | – |
| [Payment Transaction Details](../../fleet/fleet/doctype/payment_transaction_details/payment_transaction_details.json) | child | Account, Customer, Payment Entry | – | – |
| [Payment Transaction Upload](../../fleet/fleet/doctype/payment_transaction_upload/payment_transaction_upload.json) | submit | Account, Company, Payment Transaction Upload | Payment Transaction Details | Accounts Manager, Accounts User, System Manager |
| [Removal Items](../../fleet/fleet/doctype/removal_items/removal_items.json) | child | Brand, Item, Item Group, Warehouse | – | – |
| [Swap Items](../../fleet/fleet/doctype/swap_items/swap_items.json) | child | Brand, Item, Item Group | – | – |
| [Task Job](../../fleet/fleet/doctype/task_job/task_job.json) | child | Task Type | – | – |
| [Vehicle Activities](../../fleet/fleet/doctype/vehicle_activities/vehicle_activities.json) | record | Customer | Vehicle Activity Error Details | System Manager |
| [Vehicle Activity Details](../../fleet/fleet/doctype/vehicle_activity_details/vehicle_activity_details.json) | record | Customer, Item, Item Group, Vehicle, Vehicle Activities | – | System Manager |
| [Vehicle Activity Error Details](../../fleet/fleet/doctype/vehicle_activity_error_details/vehicle_activity_error_details.json) | child | – | – | – |
| [Vehicle Branch History](../../fleet/fleet/doctype/vehicle_branch_history/vehicle_branch_history.json) | record | Branch, Customer, Vehicle | – | System Manager |
| [Vehicle Classification History](../../fleet/fleet/doctype/vehicle_classification_history/vehicle_classification_history.json) | record | Customer, Item, Item Group, Vehicle | – | System Manager |
| [Vehicle Classification Log](../../fleet/fleet/doctype/vehicle_classification_log/vehicle_classification_log.json) | record | Customer, Item, Item Group, Vehicle | – | System Manager |
| [Vehicle Invoice Detail](../../fleet/fleet/doctype/vehicle_invoice_detail/vehicle_invoice_detail.json) | child | Vehicle | – | – |
| [Vehicle Item](../../fleet/fleet/doctype/vehicle_item/vehicle_item.json) | child | Item Group, Job Chargeable Reason | – | – |
| [Vehicle Transfer Log](../../fleet/fleet/doctype/vehicle_transfer_log/vehicle_transfer_log.json) | record | Customer, Vehicle | – | Fleet Administrator, Fleet Manager, Support Team, System Manager |
| [Vehicle Type](../../fleet/fleet/doctype/vehicle_type/vehicle_type.json) | record | – | – | System Manager |

## Customization exports

38 target files under fleet/fleet/custom contain 283 Custom Field, 211 Property Setter and 95 custom permission rows. These are source rows. Do not add the fixture counts to infer unique or enabled site records.

| Target | Fields | Setters | Permissions |
|---|---|---|---|
| [Address](../../fleet/fleet/custom/address.json) | 8 | 1 | 7 |
| [Billing Audit Log](../../fleet/fleet/custom/billing_audit_log.json) | 0 | 3 | 0 |
| [Billing Subscription Rate](../../fleet/fleet/custom/billing_subscription_rate.json) | 1 | 1 | 0 |
| [Bin](../../fleet/fleet/custom/bin.json) | 0 | 0 | 7 |
| [Branch](../../fleet/fleet/custom/branch.json) | 0 | 0 | 6 |
| [Brand](../../fleet/fleet/custom/brand.json) | 3 | 1 | 7 |
| [Comment](../../fleet/fleet/custom/comment.json) | 0 | 0 | 4 |
| [Company](../../fleet/fleet/custom/company.json) | 6 | 1 | 0 |
| [Customer](../../fleet/fleet/custom/customer.json) | 54 | 17 | 0 |
| [Customer Component Price History](../../fleet/fleet/custom/customer_component_price_history.json) | 1 | 9 | 0 |
| [Data Import](../../fleet/fleet/custom/data_import.json) | 6 | 3 | 2 |
| [Data Import Log](../../fleet/fleet/custom/data_import_log.json) | 0 | 0 | 2 |
| [Department](../../fleet/fleet/custom/department.json) | 0 | 1 | 8 |
| [Designation](../../fleet/fleet/custom/designation.json) | 0 | 0 | 4 |
| [Employee](../../fleet/fleet/custom/employee.json) | 7 | 25 | 5 |
| [Error Log](../../fleet/fleet/custom/error_log.json) | 0 | 0 | 2 |
| [Gender](../../fleet/fleet/custom/gender.json) | 1 | 1 | 5 |
| [Item](../../fleet/fleet/custom/item.json) | 17 | 40 | 0 |
| [Item Barcode](../../fleet/fleet/custom/item_barcode.json) | 0 | 1 | 0 |
| [Item Group](../../fleet/fleet/custom/item_group.json) | 2 | 0 | 0 |
| [Journal Entry](../../fleet/fleet/custom/journal_entry.json) | 0 | 1 | 0 |
| [Packed Item](../../fleet/fleet/custom/packed_item.json) | 0 | 1 | 0 |
| [Payment Entry](../../fleet/fleet/custom/payment_entry.json) | 3 | 0 | 0 |
| [Project](../../fleet/fleet/custom/project.json) | 0 | 0 | 5 |
| [Sales Invoice](../../fleet/fleet/custom/sales_invoice.json) | 54 | 13 | 0 |
| [Sales Invoice Item](../../fleet/fleet/custom/sales_invoice_item.json) | 39 | 4 | 0 |
| [Sales Order](../../fleet/fleet/custom/sales_order.json) | 6 | 0 | 0 |
| [Sales Order Item](../../fleet/fleet/custom/sales_order_item.json) | 37 | 0 | 0 |
| [Salutation](../../fleet/fleet/custom/salutation.json) | 1 | 1 | 5 |
| [Stock Entry](../../fleet/fleet/custom/stock_entry.json) | 1 | 2 | 8 |
| [Stock Entry Detail](../../fleet/fleet/custom/stock_entry_detail.json) | 0 | 1 | 0 |
| [Task](../../fleet/fleet/custom/task.json) | 23 | 50 | 5 |
| [Task Job](../../fleet/fleet/custom/task_job.json) | 0 | 5 | 0 |
| [Task Type](../../fleet/fleet/custom/task_type.json) | 0 | 0 | 5 |
| [User](../../fleet/fleet/custom/user.json) | 1 | 0 | 0 |
| [Vehicle](../../fleet/fleet/custom/vehicle.json) | 6 | 21 | 0 |
| [Vehicle Item](../../fleet/fleet/custom/vehicle_item.json) | 0 | 2 | 0 |
| [Warehouse](../../fleet/fleet/custom/warehouse.json) | 6 | 6 | 8 |

## Other metadata

- **Desktop Icon** — Fleet Track
- **Dock** — fleet
- **Page** — support-dashboard, support-dashboard-chat, task-sequence-board, technician_activity
- **Print Format** — CB, Local, Local and CB, Sales Invoice, Track and Trace, Track and Trace Proforma
- **Report** — Asset Movement, CRM Response Time, Daily Job Details, Demo, Item Availability Report, Vehicle Item Warehouse Status
- **Sidebar** — Fleet
- **Workspace** — Fleet Track
- **Fixture rows** — brand (7), custom_docperm (26), custom_field (31), custom_html_block (1), designation (4), item_type (4), module_profile (1), notification (2), pricing_rule (4), report (1), role (5), task_type (6), translation (1), vehicle_type (4), warehouse_type (6), workflow (2), workflow_action_master (13), workflow_state (13)
- Material Transfer Workflow on Material Transfer, exported active flag 1. Transition roles include Administrator, Technician, Material Transfer User, Support Team.
- Sales Invoice Approval Workflow on Sales Invoice, exported active flag 1. Transition roles include Accounts User, Accounts Manager.

## RPC and data access

Direct calls in non-test Python, including patches. Counts flag review sites only. SQL expression means a constructed first argument. Aliases, re-exports, decorators other than literal `frappe.whitelist(...)`, dynamic dispatch and generic REST are outside this count.

`whitelist` × 256, `guest` × 8, `default verbs` × 135, `frappe.get_all` × 218, `frappe.db.sql` × 140, `frappe.get_doc` × 264, `ignore_permissions=True` × 161, `frappe.db.set_value` × 125, `frappe.db.get_all` × 50, `SQL expression` × 19, `frappe.db.commit` × 31, `frappe.enqueue` × 2. 273 for-loops contain direct database or get calls, including nested calls.

Declared HTTP verbs below. Default includes writes. Frappe also adds QUERY to GET. Check class binding and legacy import paths before changing clients.

- [fleet/api/dashboard.py](../../fleet/api/dashboard.py) — `get_dashboard_data` (default), `transfer_to_customer` (default), `transfer_between_technicians` (default), `return_to_store` (default), `record_installation` (default), `record_removal` (default)
- [fleet/api/dashboard_chat.py](../../fleet/api/dashboard_chat.py) — `publish_job_chat` (default), `get_job_chat_messages` (default), `mark_messages_read` (default), `get_tech_unread_total` (default), `get_all_technicians_summary` (default), `get_technician_jobs` (default), `get_unread_count` (default), `get_technician_unread_summary` (default)
- [fleet/api/import_purchase.py](../../fleet/api/import_purchase.py) — `get_purchase_context` (POST), `prepare_purchase_entry` (POST), `create_purchase_entry` (POST)
- [fleet/apis/auth.py](../../fleet/apis/auth.py) — `login` (POST guest), `logout` (POST guest), `change_password` (GET, POST), `get_logged_in_user` (GET, POST), `get_session_info` (GET, POST), `get_profile` (GET, POST), `register_fcm_token` (POST)
- [fleet/apis/customer.py](../../fleet/apis/customer.py) — `fetch_customer_type` (default), `list_with_vehicle_counts` (GET, POST), `vehicle_count` (GET, POST), `get_country_dropdown` (default), `get_customer_group` (default), `create_customer` (POST), `get_customer_details` (GET, POST), `update_customer` (POST), `create_customer_address` (POST)
- [fleet/apis/dashboard.py](../../fleet/apis/dashboard.py) — `fleet_dashboard_counts_v2` (GET, POST), `counts` (GET, POST)
- [fleet/apis/filters.py](../../fleet/apis/filters.py) — `get_filter_fields` (GET, POST), `get_filter_values` (GET, POST), `get_link_options` (GET, POST)
- [fleet/apis/job.py](../../fleet/apis/job.py) — `fleet_job_action_v2` (POST), `mark_job_done` (default), `job_action` (default), `action_v2` (POST), `get_job_item_options` (GET, POST), `list_jobs` (GET, POST), `job_details` (GET, POST), `create_job` (POST), `update_job` (POST), `get_swap_item_options` (GET, POST), `upload_job_image` (POST)
- [fleet/apis/job_one_shot.py](../../fleet/apis/job_one_shot.py) — `vehicle_context` (GET, POST), `load` (GET, POST), `save` (POST)
- [fleet/apis/list_filter_utils.py](../../fleet/apis/list_filter_utils.py) — `get_filter_values` (GET, POST)
- [fleet/apis/material_transfer.py](../../fleet/apis/material_transfer.py) — `get_purposes` (GET, POST), `get_purpose_warehouses` (GET, POST), `list_transfers` (GET, POST), `get_list_filters` (GET, POST), `get_my_warehouse_inventory` (GET, POST), `get_transfer_targets` (GET, POST), `get_my_transfers` (GET, POST), `get_transfer` (GET, POST), `create_transfer` (POST), `submit_transfer` (POST), `cancel_transfer` (POST), `respond_transfer` (POST), `get_warehouse_items` (GET, POST), `check_vehicle` (GET, POST), `create_material_return` (POST), `create_material_request` (POST), `get_material_request_actions` (GET, POST), `action_material_request` (POST), `get_approval_requests` (GET, POST)
- [fleet/apis/password.py](../../fleet/apis/password.py) — `change_password` (POST), `admin_change_password` (POST), `fleet_admin_change_password` (POST)
- [fleet/apis/task.py](../../fleet/apis/task.py) — `get_my_tasks` (GET, POST), `get_task_customer_vehicles` (GET, POST), `get_task_options` (GET, POST), `get_task_jobs` (default), `respond_to_task` (POST), `start_task` (POST), `get_job` (GET, POST), `update_job` (POST), `job_action` (POST), `create_job_for_task` (POST), `upload_job_image` (POST), `get_job_types` (GET, POST), `get_profile` (GET, POST), `create_jobs` (POST), `get_vehicle_details` (GET, POST)
- [fleet/apis/vehicle.py](../../fleet/apis/vehicle.py) — `return_vehicle_item_status` (default), `list_vehicles` (GET, POST), `create_vehicle` (POST), `get_vehicle_details` (GET, POST), `get_filtered_items` (GET, POST), `update_vehicle` (POST), `add_vehicle_item` (POST), `get_item_type` (default), `get_add_assets_details` (GET, POST), `remove_vehicle_item` (POST), `update_vehicle_item` (POST), `move_vehicle_to_customer` (POST), `remove_vehicle` (POST), `get_customer_vehicles` (GET, POST), `get_available_items` (GET, POST), `get_warehouses` (GET, POST), `picker` (GET, POST), `fleet_vehicle_picker` (GET, POST), `exists` (GET, POST), `details` (GET, POST), `types` (GET, POST), `create_vehicle_type` (POST), `get_uom` (GET)
- [fleet/custom_py/advance_invoice.py](../../fleet/custom_py/advance_invoice.py) — `create_advance_invoice` (POST), `get_eligible_advance_vehicles` (default)
- [fleet/custom_py/advance_outstanding.py](../../fleet/custom_py/advance_outstanding.py) — `get_summary` (GET)
- [fleet/custom_py/billing.py](../../fleet/custom_py/billing.py) — `is_vehicle_item_chargeable` (default), `is_vehicle_item_billed` (default), `is_vehicle_item_eligible_for_invoice` (default), `get_billing_data` (default), `get_all_vehicles` (default), `get_vehicle_classification` (default), `get_customer_billing_currency` (default), `get_subscription_rate` (POST), `get_invoice_rate_code_price` (POST), `check_charge_subscription` (POST), `generate_customer_invoice` (default), `on_sales_invoice_submit` (default), `on_sales_invoice_cancel` (default), `process_sales_invoice_vehicle_logic` (default), `before_sales_invoice_submit` (default), `check_tpin_existence` (default), `get_default_billing_start_date` (GET, POST), `process_automatic_billing` (default)
- [fleet/custom_py/classification_scheduler.py](../../fleet/custom_py/classification_scheduler.py) — `generate_vehicle_classification_logs` (POST)
- [fleet/custom_py/customer_custom.py](../../fleet/custom_py/customer_custom.py) — `convert_component_price` (POST), `get_component_selling_price` (GET), `get_default_billing_settings` (default)
- [fleet/custom_py/gps_activity_import.py](../../fleet/custom_py/gps_activity_import.py) — `get_imported_gps_activities` (GET)
- [fleet/custom_py/item_warehouse.py](../../fleet/custom_py/item_warehouse.py) — `get_item_tracking_timeline` (default), `sync_all_item_warehouses` (default)
- [fleet/custom_py/sales_order.py](../../fleet/custom_py/sales_order.py) — `get_vehicle_installation_items` (POST)
- [fleet/custom_py/sales_order_advance.py](../../fleet/custom_py/sales_order_advance.py) — `get_customer_advance_defaults` (POST), `get_advance_start_date` (POST), `get_advance_items` (POST)
- [fleet/custom_py/task_assignment.py](../../fleet/custom_py/task_assignment.py) — `get_technician_employees` (default)
- [fleet/custom_py/vehicle_billing_report.py](../../fleet/custom_py/vehicle_billing_report.py) — `get_report` (POST), `download_report` (GET)
- [fleet/erpnext_events/employee.py](../../fleet/erpnext_events/employee.py) — `change_employee_user_password` (default)
- [fleet/erpnext_events/user_warehouse_hooks.py](../../fleet/erpnext_events/user_warehouse_hooks.py) — `check_user_has_employee` (default), `get_user_warehouse_status` (default)
- [fleet/erpnext_events/vehicle.py](../../fleet/erpnext_events/vehicle.py) — `get_group_by_count` (default), `bulk_transfer_vehicle_items` (default), `move_to_another_customer` (default)
- [fleet/erpnext_events/vehicle_jobs.py](../../fleet/erpnext_events/vehicle_jobs.py) — `get_vehicle_jobs` (GET)
- [fleet/fleet/doctype/job/job.py](../../fleet/fleet/doctype/job/job.py) — `get_items_in_warehouse` (default), `get_reinstallation_items` (default), `get_removable_items` (default), `check_item_available` (default), `job_action` (POST), `validate_installation_requirements` (POST), `add_in_customer_row` (default)
- [fleet/fleet/doctype/material_transfer/material_transfer.py](../../fleet/fleet/doctype/material_transfer/material_transfer.py) — `get_user_warehouse` (default), `notify_target_warehouse` (default), `get_items_in_warehouse` (default), `is_item_pending_approval` (default), `get_material_transfer_warehouse_config` (GET), `get_return_warehouse` (default)
- [fleet/fleet/doctype/task/task.py](../../fleet/fleet/doctype/task/task.py) — `get_customer_default_address` (GET), `task_action` (default), `create_jobs_from_dialog` (default)
- [fleet/fleet/doctype/vehicle_activities/vehicle_activities.py](../../fleet/fleet/doctype/vehicle_activities/vehicle_activities.py) — `download_errors` (default), `download_sim_activity_sheet` (GET)
- [fleet/fleet/doctype/vehicle_activity_details/vehicle_activity_details.py](../../fleet/fleet/doctype/vehicle_activity_details/vehicle_activity_details.py) — `get_vehicle_items` (GET, POST)
- [fleet/fleet/page/task_sequence_board/task_sequence_board.py](../../fleet/fleet/page/task_sequence_board/task_sequence_board.py) — `get_task_sequence_board` (default), `update_task_sequence` (default)
- [fleet/mobile_api/auth.py](../../fleet/mobile_api/auth.py) — `login` (default guest), `logout` (default guest), `register_fcm_token` (default), `get_logged_in_user` (default), `change_password` (default), `get_profile` (default), `get_session_info` (default)
- [fleet/mobile_api/external.py](../../fleet/mobile_api/external.py) — `get_vehicle_details` (default guest)
- [fleet/mobile_api/inventory.py](../../fleet/mobile_api/inventory.py) — `get_my_warehouse_inventory` (default), `get_transfer_targets` (default), `get_my_transfers` (default), `get_transfer` (default), `create_transfer` (default), `submit_transfer` (default), `cancel_transfer` (default), `respond_transfer` (default), `get_warehouse_items` (default), `check_vehicle` (default), `get_items` (default)
- [fleet/mobile_api/tasks.py](../../fleet/mobile_api/tasks.py) — `get_my_tasks` (default), `get_task_jobs` (default), `respond_to_task` (default), `start_task` (default), `get_job_types` (default), `get_profile` (default), `get_job` (default), `get_job_item_options` (default), `get_vehicle_details` (default), `create_job_for_task` (default), `update_job` (default), `upload_job_image` (default), `get_job_images` (default), `delete_job_image` (default), `mark_job_done` (default), `job_action` (default)
- [fleet/v2/inventory_v2.py](../../fleet/v2/inventory_v2.py) — `get_my_warehouse_inventory` (default), `get_transfer_targets` (default), `get_my_transfers` (default), `get_transfer` (default), `create_transfer` (default), `submit_transfer` (default), `cancel_transfer` (default), `respond_transfer` (default), `get_warehouse_items` (default), `check_vehicle` (default), `get_items` (default), `create_material_return` (default)
- [fleet/v2/task_v2.py](../../fleet/v2/task_v2.py) — `get_my_tasks` (default), `get_task_jobs` (default), `respond_to_task` (default), `start_task` (default), `get_job_types` (default), `get_profile` (default), `get_job` (default), `get_job_item_options` (default), `get_vehicle_details` (default), `create_job_for_task` (default), `update_job` (default), `update_swap_job` (default), `upload_job_image` (default), `get_job_images` (default), `delete_job_image` (default), `mark_job_done` (default), `job_action` (default), `check_swap_new_vehicle` (default), `get_swap_details` (default), `get_swap_new_asset_options` (default)
- [fleet/v2/utils.py](../../fleet/v2/utils.py) — `get_vehicle_types` (default guest), `get_chargeable_reason` (default guest), `get_item` (default guest), `is_vehicle_exists` (default), `get_material_permissions` (default), `sync_all_vehicle_counts` (default)
- [fleet/v3/inventory_v3.py](../../fleet/v3/inventory_v3.py) — `get_job` (GET), `get_installation_items` (GET), `get_linked_device_groups` (GET), `get_my_warehouse_inventory` (GET), `get_select_items` (GET), `get_inventory` (GET), `card_view` (GET)
