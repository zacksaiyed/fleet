---
name: fleet-access-review
description: Use for Fleet mobile API changes, guest endpoints, technician scope, chat, private files, role checks, SQL, database performance, query counts or security code review.
---

# Review a Fleet data boundary

Use the [RPC inventory](../../../docs/engineering/inventory.md) and [risk queue](../../../docs/engineering/review.md). Trace every supported alias and the generic DocType route. Record the caller, allowed verbs, input types, document scope, field projection, side effects and failure contract.

1. Compare DocPerm, Custom DocPerm, User Permission, shares and query hooks with document checks. Explicitly check roles and assignment, including non-technicians. For example, Job visibility must agree across list, details, chat history, notifications and attachment downloads. Derive user identity from the session. Check private File read and attachment ownership.
2. Prefer get_list with explicit fields. Use ignore_permissions=False for user-facing qb.get_query. Require scope proof for get_all, get_doc, raw SQL and elevated saves. Bind values, allowlist identifiers, escape hook fragments and restrict dynamic dispatch. Preserve CSRF and reject state changes on read methods.
3. Compare request and worker authority. Review deferred logs, exports, rendered errors and realtime recipients for sensitive data. Treat successful delivery as distinct from database commit.
4. Baseline query count, bytes and latency at two sizes before optimizing. Inspect plans on isolated representative data. Batch repeated references without widening permissions. Preserve order, pagination, empty results and company filters. Avoid caching private projections.
5. Add negative tests for Guest, unrelated users, former and current assignees, support and separate companies. Verify both denial and absence of side effects. Recheck v2 and v3 response shapes. Use [operations](../../../docs/engineering/operations.md) for commands.

Consult [Frappe security guidance](https://github.com/frappe/erpnext/wiki/Code-Security-Guidelines) and [Database API](https://docs.frappe.io/framework/user/en/api/database).
