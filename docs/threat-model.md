# Threat model

Assets: original files, extracted evidence, identities, grants, derived answers,
provider credentials, audit and usage records. Attackers include an anonymous
visitor, a tenant member, a member of multiple tenants and a malicious document.

Controls to verify: tenant binding on every request; deny-first object policies;
no administrative content bypass; CSRF; escaped templates; authenticated binary
download; bounded input; no external URL ingestion; provider policy by source
classification; current authorization before delivery and history access; worker
revision fencing; soft deletion without accidental grant restoration.

Risks still requiring production verification: parser exploitation, decompression
bombs, antivirus failure, container isolation, database role/RLS bypass, concurrent
quota reservations, distributed throttling, model prompt injection, backups,
dependency vulnerabilities and operational access. Prompt instructions are not
an authorization boundary. Production readiness is not claimed.
