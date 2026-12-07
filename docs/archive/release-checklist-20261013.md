# Release gates - 2026-10-13

## Completed local checks

- [x] Install and lock Python dependencies.
- [x] Django system checks, migration drift and 46 PostgreSQL tests.
- [x] Build/start local Docker services and apply migrations.
- [x] Direct SQL RLS isolation/deny test using a non-owner role.
- [x] Actual ClamAV, queued DOCX conversion and authorized lexical search.
- [x] Synthetic Persian/English image and scanned-PDF OCR in isolated containers.
- [x] CSV/XLSX/DOCX/PDF export creation in Docker.
- [x] Authenticated Edge/RTL/mobile smoke checks.
- [x] Encrypted local database/file snapshot restore drill.

## Outstanding commercial gates

- [ ] Complete the remaining implementation in limitations.md.
- [ ] Production database role separation and complete RLS coverage.
- [ ] Full account recovery, SMTP/OIDC and provider interoperability.
- [ ] S3, mixed-content extraction, source crops and locked Persian corpus.
- [ ] Live model quality, cost accounting and hybrid retrieval acceptance.
- [ ] Full graph/workflow/report scheduling/commerce/collaboration scope.
- [ ] Complete browser-size/accessibility and complex report review.
- [ ] Production TLS/metrics, consistent backup/restore and deletion reconciliation.
- [ ] Independent security, license/dependency and load testing.
- [ ] Every original acceptance criterion linked to passing evidence.

Passing local smoke tests does not authorize a commercial release.
