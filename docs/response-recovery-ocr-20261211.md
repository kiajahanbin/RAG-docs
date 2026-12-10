# Bounded response recovery and raster OCR evaluation — 2026-12-11

## Response recovery

The provider path now permits one additional generation when a completed HTTP response contains exactly one empty message and its finish reason is absent, `stop`, or `error`. A refusal, tool/function call, truncation, nonempty malformed output, invalid citation, or unknown finish reason does not qualify. Transport exceptions are not retried by this new recovery layer; existing configured-provider failover remains separate.

Both generations pass through the existing metering and budget-reservation path. Sources, current authorization, cancellation, and source revisions are checked again before the second call. The same guard now also protects legacy provider connections. No database migration or embedding-model change is involved.

Recovery is bounded to one extra generation per `chat_call`, including an individual section/synthesis call in a long analysis. It can therefore increase latency and cost; it does not promise a fixed end-to-end deadline. A second empty response is rejected normally. `empty_response_recovery` diagnostics retain the first response's usage and the recovery state without storing its prose. Long-analysis diagnostics are attached to the active stage's attempt. A `received` recovery state means an HTTP response arrived, not that final validation succeeded.

Validation: all **460 tests passed** before the final refusal-diagnostic refinement. Coverage includes a successful empty-response recovery outside database transactions, two separate ledger entries with correctly settled spending and zero remaining reservation, the two-call limit, a budget block before the second call, and authorization revoked after the first response. Local deployment is verified separately from live provider behavior.

The earlier `OUTPUT_INCOMPLETE` report did not retain the finish reason. Its zero reported output tokens alone do not prove eligibility for this narrow recovery rule. The evaluator now records safe finish-reason/empty-message diagnostics and recovery metadata so future cases can be distinguished without accepting invalid content.

## Live response results

The unchanged eight-case hybrid corpus ran three times: **21/24 passed**, with **one rejected provider response** and **two automatic vocabulary-check failures**. All three follow-up, topic-switch, missing-information, clarification, comparison, and injection-resistance cases passed. OCR uncertainty passed 1/3; summary passed 2/3. Both OCR-response failures retained valid citations, required source coverage, and the expected uncertainty behavior, but missed a frozen alternative-wording check. They remain failed scores, not retroactively accepted answers.

The rejected summary had `finish_reason=content_filter`, empty content, and HTTP success. No recovery was attempted: this is a provider filter response, not an eligible transient empty completion. No eligible empty-response recovery occurred anywhere in this live run; the recovery mechanism is proven by controlled integration tests, not by a naturally occurring live recovery. No chat transport timeout or claim-schema error occurred. Of 12 rerank calls, five timed out and seven returned valid rankings; baseline retrieval handled the five failures. All 22 embedding calls succeeded. Twenty provider answers and three local clarifications were delivered.

The median/p95 case duration was 19.143/68.078 seconds, excluding waits between cases. This result is lower than the funded December 9 score of 23/24; changes in provider behavior and wording prevent attributing the score difference to the new recovery code. A full production reliability claim is not justified.

After the live run exposed the filter reason, validation was refined to record `OUTPUT_REFUSED` for `content_filter` or an explicit refusal, with a specific user-facing explanation in both short and long analyses. Refusals remain rejected and are never automatically retried. The raw live report retains its original `OUTPUT_INCOMPLETE` code; it was not rewritten. This final diagnostic refinement is covered by targeted regression tests, rather than another paid 24-case run.

All **61 final focused tests passed**, including explicit refusals with a `stop` reason and a filtered response rejected after exactly one provider call. The final local web/worker/scheduler images were rebuilt and deployed. Hashes of all five changed application modules match the running web image; `/health/` returned 200. This is local deployment evidence, not production acceptance.

Local report: `var/verification/hybrid-recovery-20261211.json`; review package: `var/verification/hybrid-review-recovery-20261211/`. The disposable fixture was cleaned. A separate fingerprint check confirmed preservation of all 10 original documents, 10 versions, 285 chunks, and 285 embeddings. No database schema change or document rewrite was needed.

## OCR: actual image recognition

The benchmark ran the application's converter with Tesseract **5.5.0**, `fas` and `eng` available, inside a networkless, read-only Docker container. The PDFs are synthetic raster scans, not customer documents. They have no text layer; all five new PDFs were checked for images and absence of extractable text before conversion. Ground truth was written before recognition. The rendered clean image was inspected to confirm that its missing sentence was present and not clipped.

The existing 13-case suite, rerun on December 9, passed **12/13**, including the blank-page control. Its previously failing clean table still misread 19 as 9. The fresh five-case suite, frozen before recognition and run on December 11, passed **1/5**. Neither reference text nor thresholds were changed to improve scores.

| Fresh image | Character error rate | Exact numbers | Negation preserved | Result |
| --- | ---: | --- | --- | --- |
| Clean paragraph | 25.00% | No | No | Fail |
| Rotated/blurred paragraph | 27.78% | No | No | Fail |
| Faint/smaller paragraph | 28.33% | No | No | Fail |
| Clean two-column table | 1.12% | No | Not applicable | Fail |
| Rotated/blurred two-column table | 0.00% | Yes | Not applicable | Pass |

The clean paragraph omitted the sentence prohibiting extension without written buyer approval, read the 27-day number as Latin letters, and read decimal 2.5 as 2/5. The skewed version also changed the year from 1406 to 1306. The clean table changed the 31-month warranty to 21 months. The degraded table happened to pass; this is not evidence that degradation improves OCR generally.

Passing requires character error rate at most 15%, the exact normalized sequence of numbers, and preservation of critical negation terms. The clean table correctly fails despite a low overall character error rate. All new outputs retained `numeric_accuracy_unverified=true`; disagreement warnings were present on four of five cases, including the passing table. These heuristics do not detect every omitted clause and do not certify correctness.

The converter itself was not tuned against these new failures. The OCR evaluation work is complete, but unrestricted OCR quality acceptance remains open. Next OCR work should address omitted lines/negation, decimal punctuation, and digit errors, then verify on fresh untouched images as well as this regression set. Fixed-font synthetic scans do not replace multi-font customer scans, complex ruled tables, handwriting, or independent human review.

Local evidence (ignored by Git):

- `var/verification/ocr-real-20261209/`: 13 PDFs, reference text, recognized text, and report.
- `var/verification/ocr-independent-20261211-verified/`: five fresh PDFs, reference text, recognized text, report, and a clean-page preview.
- Converter source SHA-256: `7b54ffef1fbd5febe136dca378d48d597cbbcba6f25a29163ea7527262207427`.

To reproduce, use a fresh output directory and the local converter image:

```powershell
docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges --memory 768m --cpus 1 --pids-limit 96 --tmpfs /tmp:rw,noexec,nosuid,size=512m,mode=1777 -v .:/workspace:ro -v ./var/verification/ocr-new-run:/output -w /workspace --entrypoint python danasand-converter:local scripts/evaluate_ocr.py /output --independent-only
```

Use `--extended --holdout` instead of `--independent-only` for the older 13-case regression suite. Output folders with completed reports cannot be overwritten.
