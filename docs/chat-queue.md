# Durable chat queue — verified locally 2026-10-25

The code default is CHAT_QUEUE_ENABLED=false. The local environment now enables it after migration 0024, explicit worker attempt-write grants and successful regression tests. Web, worker and scheduler use the same setting.

QUEUED payloads are committed in PostgreSQL with source dependencies. Broker messages carry only the message identifier. Repeated dispatch is safe because a worker commits RUNNING before a provider call. Sources, permissions and configuration are checked again. Browser disconnects do not cancel an accepted queued job.

A claimed request is never automatically retried after a crash: the provider may already have charged it. After 45 minutes it is closed and uncertain attempts remain UNKNOWN. Queued, unclaimed work can be dispatched after broker recovery. This is not checkpoint resume or exactly-once provider execution. Long analyses still start and complete within one worker execution; completed section summaries are not persisted separately.

Payloads contain a temporary second copy of authorized evidence. Success, failure, cancellation and conversation erasure clear it. Recovery clears abandoned payloads. Database backups may retain earlier copies under the backup retention policy.

Verification: 33 queue/chat PostgreSQL tests passed inside Docker. scripts/verify_chat_queue_live.py verified real scheduler/broker/worker dispatch with a denied synthetic source, no provider call and evidence cleanup. Final web system check passed, queue configuration was True and login returned HTTP 200.

The host virtual environment is incomplete following the project move; use Docker for testing. A fresh dependency build failed fetching locked idna==3.20. Local deployment reused the existing tested image after confirming an identical requirements.lock hash, adding only updated app code. Clean-build reproducibility remains unresolved. Build log: var/verification/chat-queue-build.log.
