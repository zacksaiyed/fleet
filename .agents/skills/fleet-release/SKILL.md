---
name: fleet-release
description: Use for Fleet integration testing, CI, migration design, patches, fixtures, background jobs, scheduler changes, deployment readiness, rollback and upgrade reviews.
---

# Verify Fleet changes safely

Read [operations and baseline](../../../docs/engineering/operations.md) and [the installed lifecycle](../../../docs/engineering/overview.md). Classify evidence as offline, isolated-site or deployment. Keep pre-existing failures separate from regressions.

1. Identify exact revisions, schema and worker dependencies. Check the target is an approved disposable site before using any Bench site command. Verify installed apps, database dialect, Redis and test isolation. Never change credentials or enable tests to force a pass.
2. Trace hooks, fixtures, exported customizations and fleet/patches.txt in execution order. For example, a post-model patch needing a custom Vehicle field must account for sync_customizations running later. Follow fleet.patches.schema and test fresh, upgraded, repeated and interrupted execution. Avoid per-row commits.
3. Exercise real IntegrationTestCase behavior for roles, cancellation, rollback and concurrency. Use deterministic fake providers only at external boundaries. Validate queues both after commit and on rollback. Confirm retry behavior when a prior remote result is unknown.
4. For deployment proposals, state outage needs, restore point, rollback owner, backward compatibility, data reconciliation and metrics. Verify worker failures, duplicate effects and logs. Obtain separate migration and deployment approval before acting.
5. Record test results, skipped checks, diff scope and release risk. Do not infer MariaDB compatibility from SQLite.

Consult [Frappe migrations](https://docs.frappe.io/framework/user/en/database-migrations) and [background jobs](https://docs.frappe.io/framework/user/en/api/background_jobs).
