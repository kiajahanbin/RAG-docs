# Provider capability evidence

AvalAI base URL: `https://api.avalai.ir/v1`, key environment variable:
`AVALAI_API_KEY`. The base URL is fixed, not editable through a form.

| Role | Status | Evidence |
|---|---|---|
| chat | connectivity verified; quality incomplete | Synthetic probes succeeded for configured Sonnet and Haiku; 18-case Sonnet run had 7 valid answers and 11 HTTP 429 errors. See `var/verification/ai-acceptance-lexical.json`; this is not production quality certification. |
| vision | planned | No adapter/crop verification yet |
| embedding | adapter implemented; production activation pending | Synthetic hybrid evidence exists; real-document indexing remains disabled pending authorization. Current index uses JSON vectors and linear comparison, not ANN. |
| rerank | planned | No language/endpoint contract test performed |
| extraction | planned | No schema/provenance quality evaluation |

Names from the proposal are not assumed to exist. No model is hard-coded. SDK
retries are disabled. The initial adapter makes one bounded request, records
transport ambiguity as UNKNOWN, validates citation IDs and buffers delivery.
Full cost reservation/reconciliation and automatic retry remain planned.

Connectivity reference checked: https://docs.avalai.ir/en/libraries
