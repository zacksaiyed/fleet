app_name = "fleet"
app_title = "Fleet"
app_publisher = "XBarq Technologies"
app_description = "Fleet Management"
app_email = "info@xbarq.in"
app_license = "mit"
app_home = "/desk/fleet-track"
app_logo_url = "/assets/fleet/images/gps-svgrepo-com.svg"

add_to_apps_screen = [
    {
        "name": app_name,
        "logo": app_logo_url,
        "title": app_title,
        "route": app_home,
    }
]

# Apps
# ------------------

# required_apps = []

# Each item in the list will be shown as an app in the apps page
# add_to_apps_screen = [
# 	{
# 		"name": "fleet",
# 		"logo": "/assets/fleet/logo.png",
# 		"title": "Fleet",
# 		"route": "/fleet",
# 		"has_permission": "fleet.api.permission.has_app_permission"
# 	}
# ]

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
# app_include_css = "/assets/fleet/css/fleet.css"
app_include_js = ["item_copy.bundle.js"]

# include js, css files in header of web template
# web_include_css = "/assets/fleet/css/fleet.css"
# web_include_js = "/assets/fleet/js/fleet.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "fleet/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views

after_install = "fleet.patches.map_item_types_to_item_groups.execute"

doctype_js = {
  "Task"        : "public/js/task.js",
  "User"        : "public/js/user.js",
  "Item"        : "public/js/item.js",
  "Address"     : "public/js/address.js",
  "Employee"    : "public/js/employee.js",
  "Data Import" : "public/js/data_import.js",
  "Vehicle"     : "public/js/vehicle.js",
  "Customer"    : "public/js/customer.js",
  "Sales Invoice": "public/js/sales_invoice.js",
  "Sales Order": "public/js/sales_order.js",
  "Payment Entry": "public/js/payment_entry.js",
  "Fleet Billing Settings": "public/js/fleet_billing_settings.js",
  "Vehicle Activities": "public/js/vehicle_activities.js",
  "Vehicle Activity Details": "public/js/vehicle_activity_details.js"
}

# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
doctype_list_js = {
  "Vehicle Activities": "public/js/vehicle_activity_report_list.js",
  "Sales Invoice": "public/js/sales_invoice_list.js",
  "Item":     "public/js/item_list.js",
  "Customer": "public/js/customer_list.js",
  "Vehicle":  "public/js/vehicle_list.js",
  "Employee": "public/js/employee_list.js",
  "Task":     "public/js/task_list.js",
}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "fleet/public/icons.svg"

# Home Pages
# ----------

# application home page (will override Website Settings)
home_page = "login"

# website user home page (by Role)
# role_home_page = {
# 	"Role": "home_page"
# }

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# Jinja
# ----------

# add methods and filters to jinja environment
jinja = {
    "methods": ["fleet.printing.account_summary.get_customer_account_summary"],
}

# jinja = {
# 	"methods": "fleet.utils.jinja_methods",
# 	"filters": "fleet.utils.jinja_filters"
# }

# Installation
# ------------

# before_install = "fleet.install.before_install"
# after_install = "fleet.install.after_install"
# after_migrate = "fleet.install.after_migrate"

# Uninstallation
# ------------

# before_uninstall = "fleet.uninstall.before_uninstall"
# after_uninstall = "fleet.uninstall.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "fleet.utils.before_app_install"
# after_app_install = "fleet.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "fleet.utils.before_app_uninstall"
# after_app_uninstall = "fleet.utils.after_app_uninstall"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "fleet.notifications.get_notification_config"

# Permissions
# -----------
# Permissions evaluated in scripted ways

on_socket_event = {
    "join_job_room":  "fleet.override.job_chat.on_join_job_room",
    "leave_job_room": "fleet.override.job_chat.on_leave_job_room",
}

permission_query_conditions = {
	"Task":               "fleet.custom_py.permissions.task_permission_query",
	"Job":                "fleet.custom_py.permissions.job_permission_query",
	"Material Transfer":  "fleet.fleet.doctype.material_transfer.material_transfer.mt_permission_query",
}

has_permission = {
	"Task":               "fleet.custom_py.permissions.task_has_permission",
	"Job":                "fleet.custom_py.permissions.job_has_permission",
	"Material Transfer":  "fleet.fleet.doctype.material_transfer.material_transfer.mt_has_permission",
}
# DocType Class
# ---------------
# Override standard doctype classes

# Item opening stock customization is disabled; use standard ERPNext behavior.
# extend_doctype_class = {
#     "Item": ["fleet.override.item_opening_stock.ImportedItemOpeningStock"],
# }

override_doctype_class = {
    "Data Import": "fleet.override.data_import.CustomDataImport"
}

# Document Events
# ---------------
# Hook on document methods and events

doc_events = {
    "Address": {
        "on_update": "fleet.custom_py.address.sync_customer_email_2",
    },

    
    "User": {
        "validate": "fleet.erpnext_events.user_warehouse_hooks.validate_user_roles",
        "on_update": "fleet.erpnext_events.user_warehouse_hooks.on_update_user_roles"
    },
    "Job": {
        "after_insert": "fleet.custom_py.task_assignment.handle_job_assignment",
        "on_update": [
            "fleet.custom_py.task_hooks.sync_job_status_to_row",
            "fleet.custom_py.task_assignment.handle_job_assignment",
        ],
    },
    "Task": {
        "validate": ["fleet.custom_py.completion_lock.validate_task", "fleet.fleet.doctype.task.task.validate"],
        "on_update": [
            "fleet.override.task.sync_vehicle_data",               # Vehicle sync on Complete
            "fleet.custom_py.task_hooks.on_task_update",           # Create Jobs for new rows
            "fleet.custom_py.task_assignment.handle_assignment",   # New assignment and re-assign
        ],
    },
    "Employee": {
        # "after_insert": "fleet.erpnext_events.employee.sync_user_with_employee",
        "validate": "fleet.erpnext_events.employee.validate_employee",
        "on_update": "fleet.erpnext_events.employee.sync_user_with_employee"
    },
    "Vehicle": {
        "before_rename": "fleet.erpnext_events.vehicle_rename.before_rename",
        "after_rename": "fleet.erpnext_events.vehicle_rename.after_rename",
        "validate": [
            "fleet.erpnext_events.vehicle.validate_vehicle",
            "fleet.erpnext_events.vehicle.capture_pre_save_warehouses"
        ],
        "after_insert": [
            "fleet.erpnext_events.vehicle.after_insert_vehicle",
            "fleet.erpnext_events.vehicle.handle_manual_installation_after_insert",
			"fleet.v2.utils.update_customer_vehicle_count"
        ],
        "on_update": [
            "fleet.erpnext_events.vehicle.on_update_vehicle",
            "fleet.erpnext_events.vehicle.handle_manual_installation_on_update",
            "fleet.custom_py.customer_custom.sync_vehicle_component_prices",
			 "fleet.v2.utils.update_customer_vehicle_count"
        ],
		 "after_delete": [
            "fleet.v2.utils.update_customer_vehicle_count"
        ]
    },
    "Customer": {
        "autoname": "fleet.custom_py.customer_custom.autoname_customer",
        "validate": [
            "fleet.custom_py.subscription_rates.validate_customer_rates",
            "fleet.override.customer_warehouse.validate",
            "fleet.custom_py.customer_custom.validate_customer",
            "fleet.custom_py.billing_subscription_rate.validate_customer"
        ],
        "after_insert": [
            "fleet.override.customer_warehouse.set_customer_warehouse",
        ],
        "on_update": [
            "fleet.custom_py.subscription_rates.log_customer_rates",
            "fleet.override.customer_warehouse.set_customer_warehouse",
            "fleet.custom_py.customer_custom.on_update",
            "fleet.fleet.doctype.billing_audit_log.billing_audit_log.on_customer_update",
            "fleet.custom_py.customer_custom.update_customer_id_on_change"
        ],
        "on_trash": [
            "fleet.override.customer_warehouse.set_customer_warehouse"
        ]
    },
    "Fleet Billing Settings": {
        "on_update": "fleet.custom_py.billing_subscription_rate.on_setting_update"
    },

    "Stock Entry": {"before_cancel": "fleet.custom_py.accessory_units.prevent_job_stock_cancel"},
    "Serial and Batch Bundle": {"validate": "fleet.custom_py.accessory_units.validate_bundle"},
    "Item": {
        "before_insert": "fleet.override.item.generate_item_details",
        "before_validate": "fleet.override.item.set_item_group_from_type",
        "on_update": [
            "fleet.override.item.on_item_update",
            "fleet.custom_py.device_classification_logs.on_sim_update",
        ]
    },
    "Payment Ledger Entry": {
        "on_update": "fleet.custom_py.billing.refresh_paid_billing_flags"
    },
    "Payment Entry": {
        "on_submit": [
            "fleet.custom_py.billing.refresh_paid_billing_flags",
            "fleet.fleet.doctype.billing_audit_log.billing_audit_log.on_payment_entry_submit"
        ],
        "on_cancel": "fleet.custom_py.billing.refresh_paid_billing_flags",
        "on_update_after_submit": "fleet.custom_py.billing.refresh_paid_billing_flags"
    },
    "Journal Entry": {
        "on_submit": "fleet.custom_py.billing.refresh_paid_billing_flags",
        "on_cancel": "fleet.custom_py.billing.refresh_paid_billing_flags"
    },
    "Sales Order": {
        "validate": [
            "fleet.custom_py.sales_order.validate_vehicle_customer",
            "fleet.custom_py.sales_order.validate_installation_charges",
            "fleet.custom_py.sales_order_advance.validate_order",
        ]
    },
    "Sales Invoice": {
        "onload": "fleet.custom_py.invoice_installation_details.ensure_installation_details",
        "before_validate": [
            "fleet.custom_py.sales_order_payments.apply_customer_subscription_rates",
            "fleet.custom_py.cross_currency_advances.prepare_cross_currency_advances",
            "fleet.custom_py.sales_order_payments.enable_order_advance_allocation",
            "fleet.custom_py.invoice_installation_details.ensure_installation_details",
        ],
        "autoname": "fleet.custom_py.invoice_naming.autoname_sales_invoice",
        "after_insert": "fleet.fleet.doctype.billing_audit_log.billing_audit_log.on_sales_invoice_after_insert",
        "on_update": "fleet.fleet.doctype.billing_audit_log.billing_audit_log.on_sales_invoice_update",
        "on_update_after_submit": "fleet.custom_py.billing.refresh_paid_billing_flags",
        "validate": [
            "fleet.custom_py.sales_order_advance.prepare_invoice",
            "fleet.custom_py.billing.clear_installation_rate_codes",
            "fleet.custom_py.accessory_billing.validate_invoice",
            "fleet.custom_py.billing.process_sales_invoice_vehicle_logic",
            "fleet.custom_py.advance_outstanding.update_summary"
        ],
        "before_save": "fleet.custom_py.billing.set_pending_customer_approval_date",
        "before_submit": [
            "fleet.custom_py.zra_sales_guard.prepare_sales_submit",
            "fleet.custom_py.billing.before_sales_invoice_submit",
            "fleet.custom_py.sales_order_advance.check_invoice_overlap"
        ],
        "on_submit": [
            "fleet.custom_py.billing.on_sales_invoice_submit",
            "fleet.fleet.doctype.billing_audit_log.billing_audit_log.on_sales_invoice_submit"
        ],
        "on_cancel": "fleet.custom_py.billing.on_sales_invoice_cancel"
    }
}

# Scheduled Tasks
# ---------------

# scheduler_events = {
# 	"all": [
# 		"fleet.tasks.all"
# 	],
# 	"daily": [
# 		"fleet.tasks.daily"
# 	],
# 	"hourly": [
# 		"fleet.tasks.hourly"
# 	],
# 	"weekly": [
# 		"fleet.tasks.weekly"
# 	],
# 	"monthly": [
# 		"fleet.tasks.monthly"
# 	],
# }

scheduler_events = {
    "cron": {
		"* * * * *": [
			"fleet.fleet.doctype.job.job.reopen_expired_held_jobs",
		],
        "*/5 * * * *": [
            "fleet.scheduled.task_auto_reject.auto_reject_unaccepted_tasks",

        ],

        "0 1 1 * *": [
            "fleet.custom_py.classification_scheduler.generate_vehicle_classification_logs"
        ]
    },
    "daily": [
        "fleet.scheduled.sales_invoice_approval.process_pending_customer_approvals"
    ]
}

# Testing
# -------

# before_tests = "fleet.install.before_tests"

# Overriding Methods
# ------------------------------
#
# override_whitelisted_methods = {
# 	"frappe.desk.doctype.event.event.get_events": "fleet.event.get_events"
# }
override_whitelisted_methods = {
    "frappe.desk.listview.get_group_by_count": "fleet.erpnext_events.vehicle.get_group_by_count"
}
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
override_doctype_dashboards = {
    "Sales Invoice": "fleet.custom_py.sales_invoice_dashboard.get_dashboard_data"
}
# override_doctype_dashboards = {
# 	"Task": "fleet.task.get_dashboard_data"
# }

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]

# Request Events
# ----------------
# before_request = ["fleet.utils.before_request"]
# after_request = ["fleet.utils.after_request"]

# Job Events
# ----------
# before_job = ["fleet.utils.before_job"]
# after_job = ["fleet.utils.after_job"]

# User Data Protection
# --------------------

# user_data_fields = [
# 	{
# 		"doctype": "{doctype_1}",
# 		"filter_by": "{filter_by}",
# 		"redact_fields": ["{field_1}", "{field_2}"],
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_2}",
# 		"filter_by": "{filter_by}",
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_3}",
# 		"strict": False,
# 	},
# 	{
# 		"doctype": "{doctype_4}"
# 	}
# ]

# Authentication and authorization
# --------------------------------
on_session_creation = "fleet.mobile_api.auth.enforce_simultaneous_sessions"

# auth_hooks = [
# 	"fleet.auth.validate"
# ]

# Automatically update python controller files with type annotations for this app.
# export_python_type_annotations = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }

fixtures = [
    {"dt": "Pricing Rule", "filters": [["name", "in", ["PRLE-0001", "PRLE-0002", "PRLE-0003", "PRLE-0004"]]]},
    {"dt": "Role", "filters": [["name", "in", ["Technician", "Material Transfer User", "Fleet Administrator", "Fleet Manager", "Administrator Application"]]]},
    {"dt": "Notification", "filters": [
        ["name", "in", ["Fleet Invoice Pending Approval PDF", "Fleet Final Invoice PDF"]]
    ]},
    {"dt": "Warehouse Type"},
    {"dt": "Workflow State", "filters": [
        ["name", "in", [
            "Draft", "Completed", "Open", "Cancelled", "In Review", "On Hold",
            "In Progress", "Accepted", "Initiated", "Approval Pending",
            "Approved", "Rejected", "Pending Customer Approval"
        ]]
    ]},
    {"dt": "Workflow Action Master", "filters": [
        ["name", "in", ["Send for Review", "Send for Customer Approval", "Approve", "Customer Approve", "Reject", "Cancel"]]
    ]},
    {"dt": "Custom DocPerm", "filters": [
        ["role", "in", ["Fleet Administrator", "Fleet Manager"]]
    ]},
    {"dt": "Workflow Action Master", "filters": [
        ["name", "in", [
            "Accept", "Done", "Complete", "Re Open", "Start", "Hold", "Cancel",
            "Transfer Material", "Approve", "Reject"
        ]]
    ]},
    {"dt": "Workflow","filters": [
        [
            "name", "in", [
                "Material Transfer Workflow", "Sales Invoice Approval Workflow"
            ]
        ]
    ]},

    {"dt": "Translation","filters": [
        [
            "name", "in", [
                "rgopehkm8k"
            ]
        ]
    ]},
    {"dt": "Report", "filters": [
        ["name", "in", ["Vehicle Item Warehouse Status"]]
    ]},
    {
        "dt": "Custom Field", 
        "filters": [
            ["module", "=", "Fleet"]
        ]
    },
]

# Load API modules so @frappe.whitelist handlers under fleet.apis are registered.
import fleet.apis  # noqa: F401, E402
