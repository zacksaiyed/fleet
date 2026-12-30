# Fleet engineering instructions

Fleet manages technician work, vehicle devices, stock movements, subscriptions and payments in Frappe Desk and mobile APIs. This repository owns Fleet only. The observed Bench runs Frappe 16.68.0, ERPNext 16.61.0, Python 3.14 and Node 24. Recheck local versions on a new checkout.

## Start here

- Read applicable instructions, run `git status --short --branch`, preserve existing edits and open [engineering context](docs/engineering/overview.md). Check the [inventory](docs/engineering/inventory.md), [workflow traces](docs/engineering/workflows.md) and [review priorities](docs/engineering/review.md) for the affected path.
- Edit only approved Fleet files. Start at `fleet/hooks.py`, then `fleet/fleet/{doctype,custom,report,page}`, `fleet/public/js`, `fleet/custom_py`, `fleet/erpnext_events`, `fleet/override` or the relevant API version. Preserve legacy imports. Treat sibling apps as dependencies. Never edit core, generated assets, site configuration or backups for routine work.
- Use $fleet-transactions for billing, payments, stock and jobs, $fleet-access-review for APIs, permissions, SQL and performance, $fleet-desk for UI and reporting, $fleet-release for tests, patches and operations. Use $security-threat-model or $security-best-practices for explicit security requests. Prefer local Frappe source over examples for other frameworks.

## Adaptive AI-DLC

1. Understand the intent or reproduce the defect. Trace caller, role, document, hooks, side effects and tests. State acceptance criteria, files, native options, compatibility risk and checks. For small localized work keep this inline.
2. For money, stock, permissions, integrations, schema, infrastructure, upgrades, new modules or large changes, present the design, failure cases and rollback first. Obtain approval before implementation. Never expand scope silently.
3. Prefer existing Frappe, ERPNext and Fleet behavior, then supported extensions. Make the smallest change with regression tests. Keep UI logic in forms and authoritative rules on the server. Use existing style, translations and components. Avoid wrappers, broad exception suppression or mass formatting.
4. Check role, document, field, company and warehouse access. Whitelisting and get_doc alone grant no assurance. Restrict verbs, type inputs and bind SQL values. Preserve request atomicity, replay safety, precision and cancellation. Never bypass ledger controllers. Keep private data and credentials out of code, logs, prompts and fixtures.
5. Review the final diff, negative tests, performance, migration and release impact. Update relevant docs, record significant rule changes and report commands, results, baseline failures and gaps. Require separate approval for schema changes, migration, deployment, core edits, commits and pushes.

## Verification

From this root use `git diff --check`, `ruff check <changed-python-files>` and `ruff format --check <changed-python-files>` when available. From Bench use `node --test apps/fleet/fleet/tests/test_sales_order_advance_refresh.js` for order UI. On an explicitly isolated development setup use `bench build --apps fleet` for bundles and `bench --site <test-site> run-tests --app fleet` for integration. Never assume the default site is safe. Follow [operations and test evidence](docs/engineering/operations.md). No production readiness claim without evidence.
