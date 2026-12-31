# PRD and BRD delivery sequence

Reviewed the user-supplied PRD v1.0 and BRD v1.0 on 24 December 2026. Original documents and extracted text stay local. They are detailed drafts, not evidence of content approval or completed acceptance. This sequence combines their requirements with the user's later explicit authorization for Google login, broadcasts, public crawling and the existing hosting stack.

## Increment 1 delivered in code

- Internal Google sign-in has a dedicated entry screen with loading, retry and unavailable states. Workspace navigation appears after a session is established. Existing managed-domain, server-side role, nonce and session checks remain in force.
- Agent navigation uses Home, Batch details and Help guides. Home links to four existing tasks. Forms and contacts remain accessible inside the support resources. Management and publishing are placed in the existing admin-only workspace.
- Help guides explicitly states that approved SOPs/replies are awaiting review. No draft guide, demo alert or sample policy is published.
- Batch listing reads the stored JSON status correctly and selects observations from the latest successful run. Missing records remain retained for audit but are not labelled as newly observed.
- Generated batch-page URLs are removed in favour of the actually observed source URL. Search-empty and no-sync states differ, and pending responses are discarded on logout.

This is implementation progress, not a completed rollout or accepted PRD baseline. Manual Google sign-in, keyboard/mobile review and SST UAT remain outstanding. Existing broadcasts are plain administrator-authored notices; severity, audience, acknowledgement, expiry and business approval are not established by this increment.

## Remaining sequence

Batch date display now includes registration end and flags malformed dates, common placeholder years and timestamps without a timezone. Values remain source observations; these warnings do not establish eligibility or verify whether a date is a placeholder. Batch filters and identity/detail work remain in progress.

| Order | Requirements | Work | Dependency |
| --- | --- | --- | --- |
| 2 | FR-02, FR-03, FR-15 | Batch identity/details, source-backed filters and invalid/sentinel date handling | Keep the supplied 2,000-record export distinct from the separately authorized public crawl; preserve source scope |
| 3 | FR-04, FR-05 | Contextual forms/contact drill-down and source quality review | Resolve disputed contact rows before publishing them |
| 4 | FR-06, FR-10 | Versioned guides, approved reply variants and scoped publishing | Content owners, approved content, exact role grants and workflow decisions D04/D08 |
| 5 | FR-07, FR-11 | Update lifecycle and contextual content reports | Agreed audiences, expiry/acknowledgement and report routing/retention D04/D06 |
| 6 | FR-08, FR-09 | Evidence-backed offer history and topic answers | Historical sources, purchase boundaries, caps/variants and approval D02/D03 |
| 7 | FR-12 through FR-14, FR-16 | Department status, complete product mappings, Real Test and orientation evidence | Authorized sources and relevant domain approval |
| Later | FR-17 | Individual access verification, AI or analytics | Separate authorization, evidence and evaluation |

FR-01 is implemented as an initial navigation direction; compact home update lifecycle and exact action choices still require pilot validation. FR-10 remains partial because the existing admin/agent model does not establish the draft's proposed verifier/publisher permissions.

## Validation limits

Existing authentication/security checks and app build checks are used for this increment. No invented student data, new shared Auth configuration, DRIP changes, paid services or policy inference are needed. Production smoke checks can establish asset availability, not a completed authenticated user journey.

## Production review and open decisions

| Requirement | Scope awaiting sign-off |
| --- | --- |
| FR-01 | Confirm the three-tab navigation and the existing Test Series tab with the SST pilot under D01 and D09. |
| FR-06 | Await D04 and D08, including the ZTP SOP and approved reply variants. All 43 S5 response topics remain unpublished. |
| FR-07 | Confirm severity, expiry, audience, ETA and acknowledgement under D06. |
| FR-08 and FR-09 | Confirm historical pricing evidence, purchase eligibility and policy rules under D02 and D03. |
| FR-10 | Agree granular verifier and publisher role grants under D04. |
| FR-11 | Agree contextual report ownership, routing and retention under D04. |
| FR-12 to FR-14, FR-16 and FR-17 | Await authorized escalation, ECOM, Real Test, orientation and student or AI evidence under D02?D09 as applicable. Existing Test Series references use public discovery. |

D05 controls student access scope. D07 controls escalation operations. D10 requires the authoritative extraction contract, completeness counts, typed data and update semantics. D01?D10 remain stakeholder decisions. [Open decisions](open-decisions.md)
