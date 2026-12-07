# Implementation contract — 2026-10-12

Source of truth: `Persian_Document_AI_Commercial_Proposal.md`, version 1.1.
This repository is an intermediate implementation, not a commercial release.

## ADR-001: modular Django application

Use Django 5.2 LTS, server-rendered Persian RTL templates, PostgreSQL in
deployment, Celery for jobs and Redis as transport. SQLite is an explicit local
development/test profile; it does not validate PostgreSQL RLS or concurrency.
Use UUID tenant and resource identifiers. Every resource route contains an
immutable organization selection validated against active membership.
No default account, password, customer documents or fabricated metrics.

## Module contracts (defined before implementation)

| Module | Data | Permissions / API | Errors | Acceptance |
|---|---|---|---|---|
| accounts | Django user, DB session, login throttle | login/logout; authenticated session; CSRF | generic invalid credentials, lockout, expiry | inactive user rejected; POST logout; idle/absolute expiry |
| tenancy | Organization, Membership, Role | tenant selection requires active membership | 404 for unavailable tenant | two tabs retain their URL tenant; suspended organization denied |
| authorization | Grant, role capabilities, clearance | role AND owner/object grant; deny wins; query requires metadata/evidence | non-disclosing 404 | owner is not exempt from deny; admin has no implicit content access |
| documents | Document, Version, Chunk, Label | list/upload/detail/download/share/revoke/trash/restore | invalid format, quota, unavailable scan, missing file | private upload; original immutable; restore clears sharing |
| ingestion | Job, revision/fence, chunks | worker binds tenant/version; explicit CLI local processing | rejected/failed/review/cancelled | late results cannot resurrect deleted/restored documents |
| retrieval | normalized chunk text | authorized lexical search only in initial slice | no evidence, unsupported semantic search | Persian letters/digits normalize without changing source |
| chat | Conversation, Message, source dependencies, AI attempt | query and evidence access on all sources before provider and delivery | disabled, external policy denied, timeout UNKNOWN, invalid citations | revocation hides derived response; no fake AI fallback |
| knowledge_graph | document-label links | graph limited to metadata-authorized documents | inaccessible source omitted | private label never becomes tenant autocomplete |
| audit | immutable service-created events | organization audit capability, no source text | denied | share/revoke/lifecycle events recorded |
| operations | environment configuration, bootstrap | CLI-only first user creation | unsafe production configuration fails closed | no fixed credentials; AI-off startup supported |

## Initial vertical slice

Login → choose organization → upload PDF/DOCX/image → quarantine → explicit
processing → authorized lexical evidence → optional configured AvalAI answer →
limited citation → share/revoke → old answer hidden. Provider calls are buffered;
there is no SSE generation or automatic retry in this slice. Every model context
chunk is a dependency, not only the returned citations. No vector is fabricated.

## Trust boundaries

Browser and extracted text are untrusted. Documents are stored outside public
static paths. Production upload processing must remain closed until antivirus
and isolated conversion are configured. Local parser execution is an explicit
development-only opt-in. Application checks are mandatory even with future RLS.
No parser receives provider secrets intentionally; isolated converter remains
a release gate. No external document URLs are fetched.

## References checked

- https://docs.djangoproject.com/en/5.2/topics/security/
- https://docs.avalai.ir/en/libraries
- https://www.postgresql.org/docs/current/ddl-rowsecurity.html

Live provider capabilities, OCR quality, production installation and RLS must
have separately recorded evidence before their gates can pass.

## Extension contracts — implementation continuation

Identity adds encrypted TOTP devices, hashed recovery tokens and one-use action
challenges; setup requires a recent password-authenticated session, login verifies
TOTP before completing authentication, replay counters are transactional. Recovery,
reset and invitations use expiring single-use records, never raw tokens in logs.
Session records bind revocation to a database session; sensitive actions require
recent MFA. Tests cover replay, expiry, session revocation and owner protection.

Organization administration adds teams, folder ACLs, bounded role delegation and
ownership transfer. Every service validates organization consistency and actor
authority under a transaction. Last-owner demotion/suspension is forbidden. Folder
moves require a policy-difference preview and an explicit confirmed revision.

Workflows use immutable published definitions (states, typed transitions and
required permissions), pinned instances and append-only transition history. APIs
reject unknown transitions, untrusted expressions, stale revisions and inaccessible
documents. Graph properties/edges retain source-chunk provenance and revalidate
all supporting sources on view/export; changed evidence makes edges stale.

Billing uses integer minor units, idempotency keys, locked quota reservations,
append-only settlement entries, manual invoices and verified webhook adapters.
UNKNOWN external spend remains reserved until explicit reconciliation. Tests cover
duplicate events, over-reservation, compensating entries and suspended access.

Reports are authorized snapshots with dependency manifests, expiry and per-download
revalidation. Schedules recheck creator membership. CSV/XLSX escape formulas; Word
and PDF carry Persian font/RTL metadata. Notifications/tickets/comments remain
bound to current document access. No report job or notification bypasses revocation.

Operations adds private S3 storage, antivirus streaming, isolated converter handoff,
outbox leases/fences, transactional tenant context, restricted DB roles and RLS.
Production checks reject unsupported combinations rather than running in a weaker
mode. Backup includes checksums and a deletion journal, with restore tests required.
