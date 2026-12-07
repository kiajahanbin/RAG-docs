# Remaining work and verification limits

The local Docker installation and core product paths run and have executed test
evidence in progress.md. The original commercial proposal is not fully implemented
and the product is not ready for pilot or sale.

## Remaining implementation

- Identity: email verification, complete account recovery policy, live SMTP/OIDC
  interoperability and accessibility review of challenges. OIDC maps explicitly
  provisioned identities; it does not infer privileges from external claims.
- Authorization: complete folder management/move previews, role/team editing,
  content-inspection approval workflows, complete RLS coverage and separate runtime,
  migration and worker database privileges. Local Compose uses a privileged account.
- Ingestion/storage: S3 integration, mixed-content/embedded image extraction,
  bounding boxes/crops, structure/token-aware chunks and document quality review.
  OCR currently falls back for low-text PDF pages and supports raster image frames.
- Retrieval/AI: embeddings, pgvector indexes, hybrid retrieval/reranking, context
  budgets, model capability/quality evidence, circuit breaker and full cost-ledger
  integration/reconciliation. Current retrieval is lexical; no semantic results
  or generated answers are fabricated when AI is disabled.
- Graph: full entity extraction/editing, relationship review UI and graph filters.
  Provenance services, visibility filtering, SVG viewing and JSON export exist.
- Workflows: richer forms, access-request flows and active-instance migration.
  Published versioned state machines and guarded transitions exist.
- Reports: asynchronous/scheduled generation, richer source types and complex-table
  visual review. Current synchronous exports cover authorized document metadata.
- Commerce: plan entitlements, gateway/webhook/refund adapters, broader concurrency
  tests and provider reconciliation. Manual invoices/receipts and integer budget
  reservation/UNKNOWN/settlement primitives exist.
- Collaboration: notification delivery, mentions/tasks, saved searches, support
  replies and scanned attachments. Basic comments/favorites/tickets exist.
- Operations: production TLS, least-privileged credentials, complete monitoring,
  consistent concurrent backups, restore-time deletion journal reapplication,
  retention automation, independent security/dependency/license and load review.

## Configuration-dependent checks not performed

No live AvalAI, SMTP, OIDC, external payment or production-domain checks were run.
User explicitly selected local Docker verification. Keep credentials out of chat.
AI stays disabled in the default Compose deployment.

## Runtime boundaries

The host converter launcher must stay running. It receives Docker privileges;
web and worker containers do not. Conversion runs networkless with resource bounds,
read-only root and a non-root user. Temporary input/output is removed after
consumption; unconsumed finished output expires after one hour while the launcher
runs. Stop/start and abandoned-host recovery need broader fault-injection testing.

Local original files are private filesystem artifacts, not S3 objects. Encrypted
local backups are not automatically expired or deletion-reconciled. The local
restore drill checks table counts, file hashes and policy presence; it does not
prove full disaster-recovery or production retention compliance.

Authorization currently evaluates documents individually. No large-corpus latency
claim is made. Synthetic OCR and a few browser sizes do not establish all proposal
quality, accessibility and commercial acceptance criteria.
