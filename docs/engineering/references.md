# Engineering decisions and reference register

Review date 2026-12-30. [Map](overview.md) · [Local verification](operations.md). Recheck against installed source when versions change.

## One repository workflow

The Bench has independent Git roots. This checkout initially had no AGENTS.md, .agents skills, AI-DLC runtime, project Codex config or active non-sample Git hooks. Existing user-level Fleet guidance and Frappe development and review skills remain external. Framework Studio instructions apply only to their subtree. No global configuration, trust, hooks or plugins were changed.

The VS Code extension directory identifies 26.1218.102019 and its bundled binary reports codex-cli 0.180.0-alpha.5.1. [AWS AI-DLC v2.12.0](https://github.com/awslabs/aidlc-workflows/releases/tag/v2.12.0) documents [Codex CLI integration](https://github.com/awslabs/aidlc-workflows/blob/v2.12.0/docs/guide/harnesses/codex-cli.md) with a 0.145.0 minimum, generated developer instructions, permission rules, executable hooks and project trust. The observed version clears the numerical minimum. Equivalent end-to-end IDE support was not established. No aidlc binary or prior Fleet installation was found.

**Decision** — use the adaptive workflow in [AGENTS.md](../../AGENTS.md) and repository skills. This keeps the VS Code workflow usable without trusting generated execution or introducing a separate runtime. No AWS installer or executable hook was run or enabled. Review the pinned installer, checksums, generated config and each hook before any future switch. Replace the local lifecycle in that decision, retaining domain guidance. No separate CLI install is needed for these Markdown instructions.

[Codex documentation](https://developers.openai.com/codex/), [instruction discovery](https://developers.openai.com/codex/guides/agents-md/) and [skill discovery](https://developers.openai.com/codex/skills/) govern scope. Start a fresh session in apps/fleet. If the skill list remains stale, restart Codex. [Prompting guidance](https://developers.openai.com/cookbook/examples/codex/prompting/readme) and [workflow review](https://developers.openai.com/cookbook/examples/codex/workflow_review/readme) inform goal, constraints, acceptance evidence and iterative checks. Do not treat historical examples as installed APIs.

## Skills and provenance

Bundled skill-creator initialized four focused workflows and validated all six SKILL.md files. Bundled skill-installer listed the [official catalog](https://github.com/openai/skills) and downloaded a pinned copy for review. Neither built-in was reinstalled. The following two Apache-2.0 directories were copied into .agents/skills with licenses and reference material. Neither contains an executable script. Five reference documents carry a change notice for trailing-space cleanup. Instructions and licenses are unchanged.

- [security-threat-model](https://github.com/openai/skills/tree/49f948faa9258a0c61caceaf225e179651397431/skills/.curated/security-threat-model) for explicit threat assessments.
- [security-best-practices](https://github.com/openai/skills/tree/49f948faa9258a0c61caceaf225e179651397431/skills/.curated/security-best-practices) for requested security reviews. Its general browser and jQuery material is relevant. No Frappe backend guide is included. Use the installed Frappe sources for framework semantics.

The Playwright wrapper invokes an unpinned npx package. No browser installation was needed for this source-only change. No additional installer, service, nested AGENTS file or duplicate lifecycle was introduced.

## Version-sensitive evidence

| Reference and scope | Decision or installed source check |
|---|---|
| [Frappe docs](https://docs.frappe.io/framework/), [framework checkout](https://github.com/frappe/frappe/tree/1e59ebb8121933131de8bea83d58e8e6c80ac43b), [Document API](https://docs.frappe.io/framework/user/en/api/document), [hooks](https://docs.frappe.io/framework/user/en/python-api/hooks) | 16.68.0 model/document.py supports class extensions and overrides, lifecycle and opt-in get_doc permission checks. Preserve Data Import superclass behavior. Prefer additive hooks for new behavior. |
| [Database API](https://docs.frappe.io/framework/user/en/api/database), [security guidelines](https://github.com/frappe/erpnext/wiki/Code-Security-Guidelines) | In 16.68.0 database/query.py defaults ignore_permissions to true. __init__.py get_all sets it true. handler.py checks whitelist and verbs. GET also admits QUERY. Check resource scope separately. |
| [Migrations](https://docs.frappe.io/framework/user/en/database-migrations), [jobs](https://docs.frappe.io/framework/user/en/api/background_jobs), [form scripts](https://docs.frappe.io/framework/user/en/api/form) | Check migrate.py, utils/background_jobs.py, commands/testing.py and commands/utils.py before executing. Local patch comments and older examples do not establish field readiness. |
| [ERPNext docs](https://docs.frappe.io/erpnext/), [ERPNext checkout](https://github.com/frappe/erpnext/tree/d770a3a62e21113b61c0c9fb932ad5ee236b74ef) | 16.61.0 accounts/doctype/sales_invoice, payment_entry and stock/doctype/stock_entry own submission, cancellation, ledger and outstanding effects. Preserve native behavior. |

The installed code is the execution reference. No deployed package identity, live compatibility or blanket security clearance is implied.
