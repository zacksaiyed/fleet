# Fleet verification and release handoff

[Map](overview.md) · [Findings](review.md) · [Decisions](references.md)

## Choose the smallest adequate check

Start at the Fleet Git root. Review `git status --short --branch`, staged and unstaged changes and new files. Check `pyproject.toml`, `.editorconfig`, `.eslintrc` and `.pre-commit-config.yaml`. Ruff targets py310, line length 110, tabs and double quotes. Pre-commit pins Ruff 0.8.1, Prettier 2.7.1 and ESLint 8.44.0. Some hooks fix files. Run scoped checks first. Preserve adjacent code and avoid formatting unrelated lines. See `.github/workflows/linter.yml` for pre-commit, Semgrep and dependency checks.

From the Bench root, the following offline baseline uses no selected site.

```sh
env/bin/python -B -m unittest fleet.tests.test_subscription_activity fleet.tests.test_vehicle_item_date_backfill fleet.tests.test_swap_warehouse_movement fleet.tests.test_checkup_replacement_backfill
node --test apps/fleet/fleet/tests/test_sales_order_advance_refresh.js
```

For a future approved disposable development environment, first confirm the explicit site, installed versions, test isolation, clean synthetic data and unavailable live integrations. Never infer safety from a hostname, allow_tests, default site or local Redis. Pilot was absent in this Bench. Bench commands below were source-checked only. Replace the placeholder with an authorized target.

```sh
bench --site <test-site> run-tests --module fleet.tests.test_v16_billing_integration
bench --site <test-site> run-tests --app fleet
bench build --apps fleet
```

Use the first command for focused checks and the full app suite only on **disposable data** after reviewing the patch test below. Bench build changes shared assets. For bundle development use bench watch only in a dedicated environment. Do not start shared processes or run migrate as a routine check.

| Change | Evidence required before release |
|---|---|
| Forms, reports or RPC | Test as allowed and denied roles, including Guest, technician with and without Employee, another assignee, Support, Accounts and unrelated company. Compare REST, Desk, export, hidden fields and attachments. Assert response shape, translated errors, keyboard flow and no stale client state. |
| Sales and stock | Use IntegrationTestCase with synthetic companies, warehouse, device and dates. Cover split, tax, precision, fiscal boundaries, duplicate billing, payment allocation, hold, swap, completion, cancellation and amendment. Reconcile GL, stock ledger, serial/batch, outstanding and audit records. |
| Jobs and integrations | Run two workers against competing requests, simulate provider rejection, timeout and lost acknowledgement, check enqueue after rollback and repeated delivery. Fake external providers. Verify no sensitive values in logs or pushes. |
| Patches | Inspect schema, custom exports, fixture filters and active patches. Test clean install, upgrade from prior release, rerun and recovery after interruption. Compare row counts, scoped permissions and financial balances on isolated MariaDB. SQLite cannot validate UPDATE JOIN in backfill_component_item_type_brand.py. |

## Migration and operations

Frappe migrate.py runs pre-model patches, model sync and post-model patches before later fixture and customization sync. Fleet registers 70 post-model patch entries. `fleet/patches/schema.py::ensure_custom_fields` calls sync_customizations for Fleet. Check required columns before data access. Preserve idempotency and avoid silently rewriting applied history. Confirm effects of exported permission and property overrides. A schema, migration or deployment needs explicit approval.

**Patch test caution.** `fleet/tests/test_patch_schema_order.py` calls each registered execute with only the schema helper intercepted. Static inspection found 16 local execute functions calling that helper directly, 53 without a direct call and one imported execute. Indirect calls require review. For example, remove_unused_customer_item_fields.py directly accesses Custom Field and can delete records. Running this test with a live database could execute real patch logic. Use disposable data only. Review this before treating the suite as a harmless check.

For deployment, record release and previous revisions, workers to drain, maintenance window, dependency lock, affected queues, matching database, files and protected configuration backups, verified restore and owner. Rehearse first. Coordinate asset and worker versions. Smoke-test login, assignment, stock, billing, permissions and provider stubs. Check scheduler freshness, queue age, failed jobs, duplicate fiscal submissions, error log growth, response latency and reconciliation differences. Stop rollout on access leakage or financial drift. If schema and data are compatible, revert the approved release and assets together. Otherwise restore the rehearsed matching snapshot under approval and reconcile later transactions and external effects. Never replay a payment or tax event blindly.

## Onboarding evidence · 2026-12-30

Source-only at b2b2d6e9daa4. No production readiness sign-off.

| Command or inspection | Result |
|---|---|
| git status, rev-parse, version commands, manifests and redacted config inventory | Baseline clean in Fleet and both core checkouts. See [map](overview.md). No live site accessed. |
| Python ast.parse and json.loads on tracked files, node --check per JS file | 346 Python, 115 JSON and 56 JavaScript files passed. 90 dotted hook references, 21 JS hook paths and 70 patch entries resolved by static name/path checks. This does not exercise dispatch. |
| Four Python modules above and Node order test | 24 Python tests and 1 Node test passed. |
| env/bin/python -B -m unittest fleet.tests.test_patch_schema_order | Failed outside site context. Two tests ran, 58 subtest errors involving unbound Frappe state, app_modules, module_app or site. Migration outcome unknown. |
| Isolated billing probe | With dependency calls stubbed, a synthetic January interval fully covered returned None. Coverage through day 12 raised UnboundLocalError before frappe.throw. No database or invoice used. See F3. |
| Ruff 0.8.1 check --no-cache apps/fleet/fleet | 400 existing diagnostics including F823 and four F811. A separate --select F401 pass found 145 candidates including intentional compatibility imports. No fixes applied. |
| Ruff 0.8.1 format --check --no-cache apps/fleet/fleet | 225 files would change, 121 already formatted. No files formatted. |
| Skill creator quick_validate.py and Codex app-server skills/list | Six valid, enabled repository skills at Fleet root and fleet/custom_py, zero discovery errors with temporary CODEX_HOME. |
| codex debug prompt-input with four explicit skill prompts | Root instructions and matching skill paths present for invoice overlap, order refresh, chat access and migration planning. Prompt rendering did not expand skill bodies. Model selection and live VS Code behavior remain unverified. |

No tests reached a site. No asset build, migration, Semgrep, full dependency audit, benchmark, browser session, provider call, backup restore or deployment was performed. The installed hooks and patch test behavior merit review before using site checks. The source-only review introduced documentation and Codex metadata only.

## Next decisions

1. Confirm intended access and prioritize F1, F14, F2, F4 and F5. Require explicit approval before changing clients or permissions.
2. Approve a focused F3 regression and fix. Resolve F6 and F7 with transaction tests. Review patch execution safety and v16 CI before relying on automated release gates.
3. Once an isolated site is authorized, compare exported and database-only configuration, run the verification matrix, profile the highest-volume paths and rehearse recovery. Record only sanitized results here.

For a substantive change append a dated entry with revision, approved scope, invariants, checks, unresolved risks and next owner. For minor work use the change summary and update affected facts only.
