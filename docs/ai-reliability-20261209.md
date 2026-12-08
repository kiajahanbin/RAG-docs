# AI reliability and missing-information handling — 2026-12-09

Status: implementation and local regression checks are complete; live acceptance of the final revision is **blocked**, not passed. The configured gateway returned HTTP 403 with `insufficient_user_quota` during final verification. Live requests were stopped. No fallback on the same exhausted account was added.

## Changes

- The answer policy requires an explicit limitation when the requested fact is absent. Related payment terms cannot substitute for an unstated penalty, and a previous year's figure cannot answer a question about a different year. Absence of evidence must not become a categorical denial.
- The claim instruction is now the last system instruction, with the complete JSON contract repeated there. Schema string lengths match the local claim validator.
- Rendering supported claims preserves an explicit partial-answer limitation. All claims still undergo source, exact-quotation, and field validation first.
- A missing `claims` key is treated as an empty array only when `insufficient_evidence` is exactly `true` and `citations` is exactly `[]`. Null or malformed claims, missing claims on a substantive answer, and invalid quotations remain rejected. This compatibility rule is not a semantic proof that an abstention is correct.
- The evaluation runner records source hashes, effective schema/timeout settings, safe claim-shape diagnostics, and HTTP status. It supports explicit test-only timeout and schema overrides without changing stored connections.
- A separate five-case corpus covers absent contact information, absent year-specific information, an unstated refund percentage, and two answerable controls. It was frozen before live execution; its independent live evaluation remains pending.

The local chat connection was explicitly tested and configured with a 60-second timeout instead of 30 seconds; `CHAT_STRUCTURED_OUTPUT=true` was enabled locally. This is a bounded provider timeout, not an end-to-end response-time guarantee. Other installations must verify schema support before enabling that setting and test their connection after changing its timeout. Defaults for untested providers were not changed. Embedding models, vector dimensions, original documents, and database schema were not changed. No hidden generation retry was added.

## Evidence, including unsuccessful runs

The same frozen eight-case hybrid corpus was used with three repetitions per case. Completed reports are preserved locally rather than overwritten.

| Run | Passed / planned | Execution errors | Interpretation |
| --- | ---: | ---: | --- |
| Dec 7 baseline, `hybrid-repeated-recheck-20261207.json` | 13 / 24 | 9 | Eight transport errors, one claim-schema error, two automatic content-check failures |
| Dec 8 intermediate, `hybrid-reliability-final-20261208.json` | 22 / 24 | 2 | Two claim-schema errors; no chat transport timeout in this run |
| Dec 9 intermediate, `hybrid-reliability-20261209.json` | 18 / 24 | 6 | Five claim-schema errors and one chat transport timeout |
| Dec 9 final-code confirmation | Incomplete | 3 recorded failed cases | Stopped after repeated gateway failures; not a 24-case acceptance result |
| Independent abstention, hybrid | Not run to completion | Indexing failed | No answer cases completed |
| Independent abstention, lexical diagnostic | Incomplete | 1 recorded failed case | Stopped when account-quota exhaustion was confirmed |

The two completed intermediate runs precede the final prompt-order and missing-empty-array compatibility changes. Their scores must not be attributed to the final revision. On Dec 9's completed intermediate run, comparison and summary each passed 3/3, but the wider reliability target was not met. The final confirmation has no completed summary and must not be represented as a successful evaluation. Provider variability and configuration changes prevent interpreting these runs as a controlled causal quality improvement.

The Dec 9 intermediate run made 22 successful embedding calls, 12 rerank calls (11 successful valid rankings, one timeout with baseline fallback), and 21 chat calls (20 transport successes). HTTP success alone does not establish a valid answer: five chat outputs failed the local claim contract. Three of the 24 cases were local clarification responses.

Local verification:

- Full suite: 450 tests passed before the final narrow compatibility/prompt-order change.
- Final focused claim, output-contract, and chat-transaction suite: 59 tests passed, including persistence of the partial-answer limitation and rejection of malformed claims.
- Deployed local source hashes match the final `services.py` and `claim_contract.py`; `/health/` returned 200. This is process health, not proof of available AI credit.
- Every completed or interrupted evaluation fixture was cleaned. A separate fingerprint check confirmed preservation of all 10 original documents, 10 versions, 285 chunks, and 285 embeddings.

Local artifacts under ignored `var/verification/` include the raw reports, `hybrid-review-reliability-20261209/` (review HTML, summary, and blank human-review CSV), and `gapgpt-post-eval-preservation.json`. They are not published with credentials or private document data.

## Resume acceptance

Restore credit through the provider account, or configure and test a funded alternative connection through the admin panel. Never commit credentials. Then run the final application revision against both frozen corpora using fresh report names:

```powershell
docker compose run --rm --no-deps --user 0 -v .:/workspace -w /workspace migration python scripts/evaluate_dialogue_pair.py --dataset app/evaluation/fa-hybrid-independent-stress-20261129.json --output var/verification/hybrid-reliability-funded.json --hybrid --repetitions 3 --current-only
docker compose run --rm --no-deps --user 0 -v .:/workspace -w /workspace migration python scripts/evaluate_dialogue_pair.py --dataset app/evaluation/fa-abstention-independent-20261208.json --output var/verification/abstention-funded.json --hybrid --repetitions 3 --current-only
```

These commands make billable calls using local configured connections. Run them sequentially in the development environment. The runner creates disposable fixtures and cleans them in `finally`; do not force-kill it during cleanup. Package each completed report with `scripts/summarize_hybrid_quality.py` and the matching dataset, retain failures, and review the actual answers before closing acceptance.

This is synthetic development evidence, not production load testing, customer-pilot acceptance, or independent human review. The OCR scenario tests behavior with suspicious extracted text, not image-recognition accuracy. Exact quotations and keyword checks cannot establish semantic correctness by themselves. Both requested work items therefore retain a live acceptance step after account access is restored.
