# AI reliability and missing-information handling — 2026-12-09

Follow-up: [bounded response recovery and raster OCR evaluation, December 11](response-recovery-ocr-20261211.md). The historical runs below remain unchanged.

Status: after the account was funded, live verification of the final revision completed: **23/24 hybrid cases and 15/15 independent missing-information cases passed**. No transport timeout or claim-schema error occurred in these funded runs. One incomplete provider response was rejected, so complete answer-delivery reliability and production acceptance remain open. The earlier account-quota blocker is resolved; its interrupted runs remain documented below.

## Funded verification of the final revision

Both frozen corpora ran sequentially against the actual application with hybrid retrieval, the configured 60-second chat timeout, structured output enabled, and three repetitions. No application changes, corpus changes, or per-run timeout/schema overrides were made after funding. Failed generations were not silently retried.

| Scenario | Passed / runs |
| --- | ---: |
| Follow-up question | 3 / 3 |
| Topic switch | 3 / 3 |
| Penalty absent from the source | 3 / 3 |
| Local clarification | 3 / 3 |
| Comparison across conflicting documents | 3 / 3 |
| Instructions embedded in evidence | 2 / 3 |
| Suspicious extracted OCR numbers | 3 / 3 |
| Summary | 3 / 3 |
| Missing telephone number | 3 / 3 |
| Missing requested-year information | 3 / 3 |
| Missing refund percentage | 3 / 3 |
| Supported delivery deadline and extension condition | 3 / 3 |
| Supported service hours | 3 / 3 |

The single failed generation returned HTTP success but an incomplete output (`OUTPUT_INCOMPLETE`, zero reported completion tokens). The application rejected it. The two later scheduled repetitions of that scenario passed; they do not erase the first failure. One rerank response was structurally invalid, so retrieval retained the baseline ordering and the resulting answer passed. No provider failover or new automatic generation retry was added.

The hybrid run made 22 successful embedding calls, 12 successful rerank HTTP calls (11 valid rankings), and 21 successful chat HTTP calls (20 delivered valid answers), plus three local clarifications. The independent corpus made 19 successful embedding calls and 15 successful chat calls; its four-passage scope did not trigger reranking. All nine independent abstention cases reported insufficient evidence; all six answerable controls answered with evidence instead of abstaining. These are automatic development checks, not independent human approval.

Across both runs, 38 of 39 application cases passed. Hybrid median/p95 case latency was 14.495/27.063 seconds; independent median/p95 was 6.165/11.182 seconds. These timings include local responses/errors and exclude inter-case cooldown waits; they are not a production SLA. Compared with the Dec 7 baseline, hybrid passes rose from 13/24 to 23/24, but provider variability and configuration differences prevent a controlled causal claim.

Raw local evidence is preserved in `var/verification/hybrid-reliability-funded-20261209.json` and `var/verification/abstention-funded-20261209.json`. Review packages are in `hybrid-review-funded-20261209/` and `abstention-review-funded-20261209/`, under the same directory. Both fixtures were cleaned. A fresh fingerprint check again confirmed the original 10 documents, 10 versions, 285 chunks, and 285 embeddings unchanged. No private raw report or credential is published.

The automated missing-information scope is complete for these frozen examples. The observed timeout issue did not recur, but broader delivery reliability still has the incomplete-response case above. Human semantic review, production validation, and the customer pilot remain separate outstanding acceptance steps.

## Changes

- The answer policy requires an explicit limitation when the requested fact is absent. Related payment terms cannot substitute for an unstated penalty, and a previous year's figure cannot answer a question about a different year. Absence of evidence must not become a categorical denial.
- The claim instruction is now the last system instruction, with the complete JSON contract repeated there. Schema string lengths match the local claim validator.
- Rendering supported claims preserves an explicit partial-answer limitation. All claims still undergo source, exact-quotation, and field validation first.
- A missing `claims` key is treated as an empty array only when `insufficient_evidence` is exactly `true` and `citations` is exactly `[]`. Null or malformed claims, missing claims on a substantive answer, and invalid quotations remain rejected. This compatibility rule is not a semantic proof that an abstention is correct.
- The evaluation runner records source hashes, effective schema/timeout settings, safe claim-shape diagnostics, and HTTP status. It supports explicit test-only timeout and schema overrides without changing stored connections.
- A separate five-case corpus covers absent contact information, absent year-specific information, an unstated refund percentage, and two answerable controls. It was frozen before live execution; after funding, all 15 repeated live cases passed.

The local chat connection was explicitly tested and configured with a 60-second timeout instead of 30 seconds; `CHAT_STRUCTURED_OUTPUT=true` was enabled locally. This is a bounded provider timeout, not an end-to-end response-time guarantee. Other installations must verify schema support before enabling that setting and test their connection after changing its timeout. Defaults for untested providers were not changed. Embedding models, vector dimensions, original documents, and database schema were not changed. No hidden generation retry was added.

## Earlier evidence, including unsuccessful runs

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

## Reproduce the verification

Use a funded, tested connection configured through the admin panel. Never commit credentials. Run the application revision against both frozen corpora using fresh report names:

```powershell
docker compose run --rm --no-deps --user 0 -v .:/workspace -w /workspace migration python scripts/evaluate_dialogue_pair.py --dataset app/evaluation/fa-hybrid-independent-stress-20261129.json --output var/verification/hybrid-reliability-funded.json --hybrid --repetitions 3 --current-only
docker compose run --rm --no-deps --user 0 -v .:/workspace -w /workspace migration python scripts/evaluate_dialogue_pair.py --dataset app/evaluation/fa-abstention-independent-20261208.json --output var/verification/abstention-funded.json --hybrid --repetitions 3 --current-only
```

These commands make billable calls using local configured connections. Run them sequentially in the development environment. The runner creates disposable fixtures and cleans them in `finally`; do not force-kill it during cleanup. Package each completed report with `scripts/summarize_hybrid_quality.py` and the matching dataset, retain failures, and review the actual answers before closing acceptance.

This is synthetic development evidence, not production load testing, customer-pilot acceptance, or independent human review. The OCR scenario tests behavior with suspicious extracted text, not image-recognition accuracy. Exact quotations and keyword checks cannot establish semantic correctness by themselves. Funding resolved the account-access blocker; the remaining delivery failure and broader acceptance limits are described in the funded-verification section above.
