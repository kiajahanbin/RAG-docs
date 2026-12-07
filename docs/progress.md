# Execution evidence - 2026-10-13

Update 2026-10-14: document multi-selection now scopes both retrieval and generation;
empty/unauthorized selections fail closed. All 48 PostgreSQL tests pass. Compose
reads the AvalAI flag/key/model/allowlist from `.env`; missing credentials and model
still prevent live activation. See avalai-local.md for setup and organization policy.

User-selected target: local Docker. No production deployment or live provider
validation was requested for this verification pass.

## Observed results

| Check | Result |
|---|---|
| Dependencies | Installed; exact application versions in requirements.lock |
| Django system check | Passed |
| Migration drift | No changes detected |
| Python compileall | Passed |
| PostgreSQL full suite | 46 tests passed; separate disposable test database |
| RLS direct SQL | Non-owner, non-superuser, NOBYPASSRLS role cannot read another tenant's documents or explicitly denied documents |
| Docker builds and migrations | Application/converter built; core 0001-0004 and Django migrations applied |
| Service startup | PostgreSQL, Redis, ClamAV and web healthy; worker and scheduler running |
| Queued DOCX processing | Actual ClamAV CLEAN, isolated conversion, READY, searchable chunk |
| Antivirus rejection | Standard harmless EICAR signature rejected; temporary test file removed |
| Exports | CSV, XLSX, DOCX and PDF produced in Docker |
| Edge | Ten authenticated pages returned 200; RTL; 390px mobile width; no JavaScript page errors |
| OCR | Synthetic English and Persian text recognized in PNG and scanned PDF |
| Converter restrictions | UID 65534, loopback interface only, zero effective Linux capabilities |
| Encrypted restore drill | Six table counts, five private-file checksums and 25 RLS policies verified in a disposable database |

Browser screenshots are under `var/verification/`. Synthetic smoke accounts and
files are created only by the explicit smoke script and removed by its cleanup.
The restore archive is encrypted and retained under `var/backups/`.

## Implemented since the initial slice

- TOTP enrollment, replay protection, one-use recovery codes, bounded/revocable
  sessions, manager MFA enforcement, password reset adapter, invitations, mapped OIDC.
- Teams, inherited folder grants, constrained role delegation, owner transfer and
  source-level PostgreSQL policies with request tenant context.
- Version switching, extraction correction, stale derived artifacts, purge journal,
  outbox dispatch and expired-lease recovery.
- Versioned workflows and transition history, manual invoices/receipts, idempotent
  budget reservations and ledger settlement.
- Four report formats with dependency revalidation, graph provenance services/SVG,
  comments, favorites and basic support tickets.
- Local Persian font, real ClamAV, isolated LibreOffice/Tesseract converter,
  OCR provenance and bounded temporary converter artifact cleanup.

## Defects found and fixed by local checks

Session rotation lost its revocation record; manager roles could miss mandatory
MFA; grant-revocation forms submitted translated permission labels; scheduler
connections could remain broken after database restart; the worker started before
ClamAV readiness; Celery's umask blocked the unprivileged converter from reading
its dedicated input mount. Regression tests cover session tracking, manager MFA,
rendered revoke-form behavior and preservation of OCR source kind.

## Limits of this evidence

This is functional local evidence, not a completed commercial acceptance matrix.
RLS testing does not make the privileged local Compose account a safe production
runtime role. Synthetic OCR is not the locked Persian quality corpus. The backup
drill does not demonstrate production RPO/RTO, concurrent snapshot consistency,
or deletion-journal reapplication after restoring older customer data. Live AI,
mail, OIDC and payment-provider checks were not performed. Remaining implementation
is listed explicitly in limitations.md and requirements-traceability.md.

## 2026-10-16: supervisor and billing changes

Persian code-based UI/UX/technical/AI review is in ../review.md. Added explicit platform supervisor role, MFA-gated operations dashboard, audited organization/user status changes and session revocation. No implicit content privileges. Billing disabled in Compose, HTTP views, navigation and invoice/receipt service operations; existing records preserved. Migration 0005 applied. All 58 PostgreSQL tests passed; system and migration-drift checks passed. Edge desktop/mobile panel rendering and billing route/navigation checks passed with disposable fixtures, removed afterward. Existing kia account granted supervisor role without changing credentials. See supervisor.md.


## 2026-10-16 — Commercial review and image CAPTCHA

Expanded review.md with backend/UI feature matrix for users, organizations, lifecycle, APIs, operations and AI. Replaced arithmetic CAPTCHA with session-bound six-character PNG, five-minute expiry, one-use validation, CSRF-protected refresh and issuance throttling. Added expiry cleanup and migration 0006.

Validation: 61 PostgreSQL tests passed; Docker web/worker/scheduler rebuilt and restarted; migration 0006 applied; makemigrations --check reported no changes. Edge mobile verification passed image loading, refresh invalidation, input preservation, no horizontal overflow and no JavaScript errors. Screenshot: var/verification/login-captcha.png. Accessible alternative remains unimplemented; missing commercial CRUD features are documented, not implemented in this change.


## 2026-10-16 — Commercial implementation, ongoing

Implemented platform lifecycle forms and transfer-aware tombstones, tenant role/team/folder management, document metadata concurrency and polling, conversation dependencies and request quotas, SQL lexical ranking, durable report queue, pending-job reconciliation, health probes, support desk, session-authenticated v1 document API, and offline audio CAPTCHA. Applied migrations 0007–0013 and rebuilt local Docker services. Installed DanasandLocalConverter scheduled task. 74 PostgreSQL tests passed, four-width browser form checks passed, live antivirus/converter/report smoke checks passed; disposable fixtures cleaned. External AI was mocked for tests. See implementation-status.md for exact limitations and outstanding P0/AI/infrastructure work; the entire review is not complete.

Final offboarding regression: pending invitations expire on account deletion, and folder-only ownership requires a successor. 75 PostgreSQL tests passed; Docker images rebuilt and services restarted with these fixes.
