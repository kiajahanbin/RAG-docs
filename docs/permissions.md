# Access rules

The registry is `app/authorization/policy.py`. Active user + active organization
membership + matching tenant + clearance + role capability + owner or object
allow are required. An explicit deny overrides every allow, including ownership.
An organization management capability gives no implicit document access.

`document.query` also requires `document.view_metadata` and
`document.view_evidence`. Granting query expands these dependencies. Read and
download remain separate. Query access still discloses document information and
does not prevent gradual reconstruction of its contents.

Grants apply only to active members of the same tenant. The grantor must possess
all delegated actions and the recipient's role must support them. The initial UI
only offers query, read and download. Editing roles and memberships requires a
future authorized administration module; there is no unprotected admin site.

Derived message visibility is checked against every source version sent to the
model on every history request. Version replacement, trash, suspension or revoke
can hide the entire answer. Sharing a conversation is not yet supported.

The current grant schema merges identical user/action/effect entries. Independent
group/folder grant origins and effective-access previews are planned, not claimed.
