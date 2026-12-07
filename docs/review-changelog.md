# Current review - 2026-10-13

Dependencies and Docker runtime blockers below are historical and resolved.
See progress.md for current verified results and limitations.md for remaining work.

# Implementation review notes

2026-10-12: retained the Persian proposal unchanged. Added stage-zero design and
an intermediate local development slice. Kept all commercial scope in the backlog.

Review fixes applied: evidence title also requires metadata permission; worker
publication rechecks suspension after extraction; query permissions expand to
metadata/evidence; trash/restore increments a revision and clears old sharing;
dependency history checks all supplied sources; no default provider/model/key;
production refuses the local parser bypass. UI statuses are translated to Persian.

Unresolved: missing dependencies block runtime validation. Initial migration was
snapshotted offline and must pass Django's drift check before use. Dependency
pins and production deployment remain unfinished rather than presented as verified.
