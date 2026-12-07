# Initial HTTP contract

All mutations use POST and Django session authentication plus CSRF. Resource URLs
include a UUID organization, checked against active membership. Unavailable
organizations/documents return 404 without existence details. Production API
versioning, service accounts, pagination and OpenAPI remain planned.

| Method | Route | Permission / result |
|---|---|---|
| GET/POST | `/accounts/login/` | Generic failure, account/IP throttle |
| POST | `/accounts/logout/`, `/accounts/logout-all/` | Current/all DB sessions |
| GET | `/o/{org}/` | Authorized metadata only |
| POST | `/o/{org}/upload/` | `document.upload`; multipart file/title/labels; one file |
| GET | `/o/{org}/documents/{id}/` | `document.view_metadata`; full chunks require read |
| GET | `/o/{org}/documents/{id}/download/` | `document.download`, READY; attachment only |
| POST | `/o/{org}/documents/{id}/share/` | `document.share`; user_id, actions, effect, revoke |
| POST | `/o/{org}/documents/{id}/trash/` | `document.delete`; revision fence |
| GET | `/o/{org}/trash/` | Only resources restorable by current user |
| POST | `/o/{org}/documents/{id}/restore/` | `document.restore`; 30 days, private reprocessing |
| GET/POST | `/o/{org}/chat/` | GET lexical search; POST optional buffered generation |
| GET | `/o/{org}/evidence/{chunk}/` | Current version, evidence + metadata permissions |
| GET | `/o/{org}/graph/` | `graph.view` plus authorized source metadata |
| GET | `/o/{org}/audit/` | `audit.view`; no document text |
| GET | `/api/o/{org}/documents/` | JSON authorized metadata, count |
| GET | `/api/o/{org}/search/?q=...` | JSON permitted chunks; `mode=lexical_only` |
| GET | `/health/` | DB reachability; not full deployment readiness |

UI mutations redirect with Persian success/error messages; validation errors do
not become fabricated success. JSON list/search routes are read-only. No media
directory is published. UUIDs are identifiers, not authorization credentials.
