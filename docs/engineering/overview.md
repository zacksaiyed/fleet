# Fleet engineering map

Baseline on 2026-12-30. Start Codex in `apps/fleet` or below it. The surrounding Bench has no Git root. A session opened above Fleet should explicitly read `apps/fleet/AGENTS.md` and open the Fleet repository for project skill discovery.

| Question | Reference |
|---|---|
| Which fields, children, read roles, reports and RPCs exist? | [Source inventory](inventory.md) |
| How do jobs, billing, stock, chat and imports reach ERPNext? | [Business workflows](workflows.md) |
| What needs attention and how do we verify a fix? | [Security, reliability and performance backlog](review.md) |
| What can run safely and what was actually checked? | [Operations, test baseline and handoff](operations.md) |
| How should Panic Buttons and Immobilizers be tracked? | [Accessory setup, billing and acceptance checks](accessory-tracking.md) |
| Which evidence governs changes? | [Reference register and decisions](references.md) |

## Boundaries verified from local source

| Location relative to Bench | Revision and ownership |
|---|---|
| apps/fleet | 0.0.1, fleetv16, b2b2d6e9daa4. Initially clean, no configured tracking branch. HEAD was 913 commits ahead of the local upstream/fleetv16 ref. Verify the intended comparison base before integration. |
| apps/frappe | 16.68.0, version-16, 1e59ebb81219. Framework, Desk, persistence, auth, workers and realtime. |
| apps/erpnext | 16.61.0, version-16, d770a3a62e21. Standard sales, purchasing, stock, projects and accounting controllers. |
| sites, config, Procfile | Runtime and deployment inputs outside the app repo. No site data inspected. Generated assets, virtualenv, logs, keys, archives and database backups are outside source scope. |

Both core checkouts were clean at their local tracking tips. No local core delta detected. This does not verify remote provenance or live deployment revisions. Only Fleet is in scope. Other Bench entries, mobile binaries and third-party implementations are excluded. The optional DigiTax boundary is documented because Fleet changes invoice hook dispatch. No assumption about which apps are installed on a site.

## Runtime topology

```mermaid
flowchart LR
  Desk[Desk forms and reports] --> Web[Frappe web]
  Mobile[Mobile client] --> Web
  Web --> Fleet[Controllers and doc_events]
  Fleet --> ERP[ERPNext documents]
  ERP --> DB[(Site database)]
  Fleet --> DB
  Fleet --> Queue[(Redis queue)]
  Scheduler[Bench scheduler] --> Queue
  Queue --> Worker[Worker]
  Worker --> DB
  Worker --> Fleet
  Fleet --> RT[Redis and Socket.IO]
  RT --> Desk
  Fleet --> Push[Firebase]
  Fleet --> Tax[Optional tax submit hook]
```

This diagram describes code paths, not live connectivity. The local Procfile declares web on 8000, Socket.IO, asset watch, scheduler and a worker plus separate Redis cache and queue. The non-Fleet frontend process is unrelated. Common configuration declares one background worker, 33 Gunicorn workers and Socket.IO on 9000. These values do not establish running process counts. Cache binds loopback 13000 with 392 MB allkeys-lru and no persistence. Queue binds loopback 11000. Check queue durability separately. Fleet uses Frappe cached settings and item metadata, for example in `custom_py/subscription_rates.py` and `custom_py/billing.py`. Redis cannot establish ledger truth.

Bench 5.31.0, env/bin/python 3.14.7, Node 24.19.0, npm 11.17.0, Yarn 1.22.22, local Redis binary 7.0.15, MariaDB client 10.11.14 and Python SQLite 3.53.1 were observed. Both database types occur in Bench configuration. Fleet site mapping, server versions, indexes, services, backups, proxy, TLS and scheduler health are unknown. No Fleet Docker or production deployment manifest identified. Frappe's Python constraint is 3.14.x and Node is at least 24. Fleet's broader Python and Frappe ranges alone do not describe this stack.

## Installed lifecycle

Source paths below are relative to apps/frappe/frappe. In `model/document.py`, inspect insert, _save, run_before_save_methods, run_post_save_methods and hook. Ordinary paths, omitting internal checks and special flags, are as follows.

| Operation | Before persistence | After parent and children persist, still inside transaction |
|---|---|---|
| Insert draft | create permission, link checks, before_insert, naming including autoname where applicable, before_validate, validate, before_save, internal validation | after_insert, on_update |
| Save draft | freshness and access checks, before_validate, validate, before_save, internal validation | on_update |
| Submit existing draft | before_validate, validate, before_submit, internal validation | on_update then on_submit |
| Cancel | before_cancel, workflow state handling | on_cancel, link checks |
| Change submitted record | before_update_after_submit, internal and allowed-field checks | on_update_after_submit |
| Delete | separate model/delete_doc.py path, on_trash before deletion under normal flags | after_delete |

Save paths also clear caches, notify and run on_change. Controller handlers precede registered document event handlers. Check other installed apps and ordering before relying on a combined result. `app.py::sync_database` commits successful unsafe requests or flagged commits and otherwise rolls back. Uncaught failures normally roll back pending writes. `utils/background_jobs.py` runs queued work in a separate transaction. An explicit commit, caught exception or remote effect changes the failure boundary. Use enqueue_after_commit for jobs needing saved rows. Do not assume a successful enqueue means work completed.

## Coverage and maintenance

The Fleet Git tree included the following paths before onboarding. Counts cover tracked files only.

| Coverage | Files and review depth |
|---|---|
| Domain and metadata | fleet/fleet 246, fixtures 18, desktop_icon 1 and dock 1. Parsed schemas, roles, links and fixtures. Traced primary controllers and both exported workflows. |
| Business logic | custom_py 36, erpnext_events 6, override 6, billing 2, printing 2 and scheduled 3. Reviewed critical handler chains, with supporting modules indexed. |
| Interfaces | api 19, apis 15, mobile_api 5, v2 3, v3 5. Indexed direct decorators and sampled authorization, serialization, chat and job paths. |
| Frontend | public 34, templates 3, www 1. Reviewed form registrations, bundle entry, selected actions and redirects. |
| Engineering | patches 74, tests 42, config 1 and 17 root or package-level files. Includes nested tests counted separately by the inventory across all directories. |

The inventory enumerates the starting Git tree and parses Python and JSON, with separate syntax checks for JS. Follow schema links for naming, validation flags and full permission rows. The workflow and review documents identify manually traced paths. Metadata-only coverage includes secondary pages, print variants, every exported customization set and dashboard metadata. Test files, patches, long mobile handlers and individual API branches were indexed with selective source review. No claim of exhaustive line-by-line review.

Database-only Client Scripts, Server Scripts, Workflows, Property Setters, custom roles, User Permissions, notifications, translations, Web Forms, reports and print overrides are unknown. No standalone Client Script, Server Script or Web Form fixture appeared in the inventory. With future authorization compare metadata names and counts on an isolated clone, reconcile differences against fixtures and custom exports, and exclude record contents. No standalone manufacturing, payroll or fixed-asset accounting implementation was established in Fleet. Asset Movement concerns warehouse movement. HR and CRM coverage is limited to linked employees, assignments, customers and support metrics.

Refresh the relevant rows when hooks, permission models, APIs or patches change. Record date, revision, checks and open decisions in [operations](operations.md). Prefer regression tests for repeated defects. Keep this map short.
