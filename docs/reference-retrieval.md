# Bounded reference retrieval

Opt in with `REFERENCE_RETRIEVAL_ENABLED=true` in the local environment and recreate the web service. Default is false. No additional model is needed. Keep disabled until representative document evaluation confirms that adding referenced evidence improves answers.

The controller follows explicit numeric article references only inside the same authorized current document version. It stops after two rounds, six lookups or four added chunks. Missing, ambiguous, suffixed and numerically unverified references are not followed. It requires article headings at chunk starts; arbitrary chunk boundaries and OCR can prevent matches. It does not follow cross-document citations, browse the web, execute instructions, or prove evidence sufficiency. This is deterministic multi-hop RAG, not an LLM planning agent.

Run `python scripts/test_postgres.py tests.integration.test_ranked_retrieval` for linked-article, authorization, scope, ambiguity and round-limit regression checks. Synthetic retrieval gains do not establish answer accuracy. The evaluation report records `reference_retrieval_enabled` for reproducibility.

## Comparison evidence, 2026-10-24

Initial results are now preserved: reference traversal fills unused slots only. A full result list is unchanged. This avoids losing existing evidence but may miss useful references when all slots are occupied.

On fa-reference-dev (5 synthetic cases, 4 answerable), mean Recall@8 improved from 0.8333 to 1.0; MRR stayed 1.0. On fa-quality-dev (14 cases), recall and MRR were unchanged at 1.0. Reports are stored under var/verification with references-False/True suffixes. These are development retrieval checks, not independent answer-quality estimates. No provider calls were made. Global activation remains off.
