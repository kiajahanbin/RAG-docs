# Requirements and delivery evidence

Status vocabulary: planned / partial / implemented / verified / blocked. A verified
subtask does not verify its parent requirement. All proposal sections remain in
scope. See `progress.md` for actual commands and observed results.

| Requirement | Work packages / module owner | Dependencies | Schema / endpoints | Acceptance | Status |
|---|---|---|---|---|---|
| REQ-IDENTITY | accounts: login, sessions, MFA, CAPTCHA, reset, email verification, OIDC | environment, mail/IdP | user/session/throttle; /accounts/* | AC-16,17, reset/SSO | partial |
| REQ-AUTHZ | tenancy/authorization: roles, teams, grants, deny, clearance, RLS, delegated roles, ownership transfer | identity, PostgreSQL | organization/member/role/grant; /o/:id/* | AC-06–09,24,29–31,36,37,39 | partial |
| REQ-INGEST | documents/ingestion: upload, quarantine, scan, isolated conversion, PDF/Word/image/OCR, versions, correction, job retries | storage, antivirus, converters | document/version/chunk/job; upload/status/retry | AC-02,03,12–14 | partial |
| REQ-RAG | retrieval/chat: Persian lexical+vector/RRF, rerank, image crop, evidence, generation, secure history, quality suite | ingestion, verified provider | chunk/index/message/dependency; search/ask/evidence | AC-04,05,15,20,26,34,35,38 | partial |
| REQ-GRAPH | knowledge_graph: restricted labels, entities, provenance, relationships, stale review, graph filters/export | documents, authorization | labels/edges/provenance; graph | AC-10,11,12,30 | partial |
| REQ-WORKFLOW | workflows: versioned definitions, transitions, forms, review, access requests, active-instance migration | authorization, audit | definitions/instances/transitions | invalid transitions and version migration | partial |
| REQ-REPORT | reports: authorized builder, scheduling, PDF/DOCX/CSV/XLSX, expiry/revalidation | documents, jobs, local font | report/job/artifact; reports | AC-21,25 | partial |
| REQ-COMMERCE | billing: plans, entitlements, quota reservation, usage ledger, invoices, manual settlement, payment adapter/webhooks | provider, transactions | reservation/usage/invoice/payment | AC-18–20,32,33 | partial |
| REQ-UX | templates: Persian RTL library/chat/graph, user/org/platform/finance/audit panels, dark mode, onboarding, accessibility | corresponding real APIs | server-rendered pages | AC-22; 360/768/1280/1920 review | partial |
| REQ-LIFECYCLE | documents: trash, private restore, retention hold, purge manifest, fencing, ownership transfer | storage, ingestion | lifecycle/deletion journal | AC-13,27,28,39,41,42 | partial |
| REQ-OPS | operations: Docker, TLS, restricted credentials, S3 provisioning, metrics/tracing, backup/restore, load/security scans | infrastructure | bootstrap, readiness, runbooks | AC-01,23,36,40 | partial |
| REQ-COLLAB | notifications/support: comments, tasks, mentions, saved searches, favorites, scanned ticket attachments | authorization, mail | comments/notifications/tickets | current permissions before notification | partial |

## Delivery gates

Phase 0: architecture, threat model, module contracts, dependency pins, provider
capability report, schema and page design. Provider validation requires settings.
Phase 1: identity + tenant/role/object access, MFA, actual PostgreSQL RLS tests.
Phase 2: safe ingestion, extraction, review, versions and lifecycle.
Phase 3: grounded retrieval/chat and locked Persian evaluation.
Phase 4: provenance graph and versioned collaboration workflows.
Phase 5: reports, plans, quota accounting and real settlement.
Phase 6: complete role-specific panels and accessibility review.
Phase 7: independent security, load, clean deployment, restore and pilot.

No phase is declared complete until all its required evidence exists.

## Current mapping update - 2026-10-13

All parent requirements remain partial. Local implemented and tested subtasks are
listed in progress.md; specific unfinished subpackages are in limitations.md.
No parent acceptance gate is inferred from a schema or a passing smoke test.
