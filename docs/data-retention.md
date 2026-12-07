# Current retention behavior — 2026-10-18

Current sources: `app/documents/services.py`, `app/documents/lifecycle.py`,
`app/documents/storage.py`, and `scripts/verify_local_restore.py`.

- Trash immediately removes normal access; original bytes remain. Restore within
  30 days checks permission and file existence, increments the revision, removes
  direct sharing and creates a new ingestion job. Derived answers recheck sources.
- Authorized permanent deletion creates a DeletionRecord and PURGE_PENDING state.
  The scheduler executes pending deletion requests; a retention hold blocks them.
  This is NOT automatic deletion of every document on day 31.
- Purge removes stored versions and dependent artifacts, invalidates derived
  content, clears document metadata and updates storage accounting. Deletion
  records remain for replay. The S3 adapter removes object versions/delete markers.
- The encrypted restore drill restores to an isolated database/directory and
  reapplies the latest deletion journal before verification; live data is not
  overwritten. Preserve current deletion journals separately from old snapshots.
- Account tombstoning is an operational lifecycle action, not proof of removal of
  every personal datum from audit logs, external providers or historical backups.

Open production requirements: approved retention by data class, independent backup
storage, key rotation/recovery, recurring restore drills, provider retention terms,
and separate audit-log retention. Local tests do not certify legal compliance or
immutable production storage. Latest drill evidence: `var/backups/latest-drill.json`.
