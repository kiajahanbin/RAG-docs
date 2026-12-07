# Human answer acceptance gate

Run locally; no provider request or database access is needed:

```powershell
.venv\Scripts\python.exe scripts/summarize_ai_review.py --dataset app/evaluation/fa-smoke.json --report var/verification/ai-live-20261022.json --review var/verification/ai-human-review-20261022.json
```

Exit 0: all cases reviewed and passed. Exit 1: pending or failed cases. Exit 2: invalid or altered worksheet. A successful exit certifies only the worksheet contract, never production readiness.

For each reviewed case fill reviewer, reviewed_at (ISO timestamp including timezone), verdict, abstention_correct, claims and notes. Claims use text, evidence_ids, supported (boolean), and rationale. Evidence IDs must be cited by the original answer. Review every material assertion, especially numbers, dates, negation, exceptions, and comparison claims. Mark a case fail when evidence is absent or contradictory. Never edit original answer or evidence in the worksheet. For correct abstentions with no expected sources, claims may be empty. Service errors must fail; incomplete review stays pending.

Before release, create a versioned representative Persian benchmark with separate development and held-out test sets. Include factual questions, paraphrases, numeric/date exceptions, no-answer cases, document scope, long summaries, multi-document comparisons and hostile source instructions. Have a qualified reviewer independently establish reference answers and source locations. Do not reuse generated answers as ground truth. Report provider errors, local refusals, reviewed acceptance, retrieval quality and latency separately. Agree acceptance thresholds before final testing.
