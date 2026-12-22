# Implementation plan and engineering decisions

## Scope for this foundation

Use the supplied prototype for visual direction and source documents for evidence. The initial directory implements forms, consistent escalation mappings, deterministic search/filters and source references. A subsequent explicit user request authorizes admin-written issue broadcasts with per-user notifications; delivery choices were delegated and in-app delivery selected. Preserve the remaining wider scope in the traceability matrix. Proposed P0/P1 labels are not approved release commitments.

## Completed

1. Inspect workspace/applicable instructions and initialize a separate repository. Workspace itself is not a Git repository; no unrelated project modified.
2. Read current proposal and native-sheet metadata. Extract bounded values, notes and actual hyperlinks; inspect operational trackers only at header level. Inventory hidden and unreviewed scope.
3. Build pure parser and repeatable ignored runtime imports. Preserve raw values/provenance; hold duplicates, possible aliases, unassigned notes and all unvalidated responses.
4. Build focused agent directory: forms, escalation contacts, search, group/fill-by filters, source links, timestamps, slash shortcut and native details dialog.
5. Verify parser, search, source mapping, import stability and local server boundaries. Browser acceptance remains blocked by this session's unavailable browser capability.

## Engineering choices

- Python 3.11 standard library serves the loopback preview and builds normalized directory files. The confirmed announcement feature uses a separate ignored SQLite file via the standard library; no separate database service, package install or paid API.
- Browser ES modules keep this small directory dependency-free. Installed Node 20.20.0 checks JavaScript through stdin. The environment's npm launcher failed with EPERM; no dependency installation was needed. The app runtime does not need Node.
- Explicit static routes never expose local files. Non-loopback Host headers, write methods, caching and CORS are rejected/disabled; restrictive CSP and safe text rendering protect this local preview. Shared hosting still requires confirmed identity and access controls.
- Actual contacts/source data belong in ignored local/. Only consistent directory records are projected through the local API; raw exports and review variants have no app endpoint.
- The API explicitly lists permitted fields at record, source, tracker and contact levels. Unexpected local fields are excluded. Escalation parsing uses only the exact visible current mapping tab; historical/helper/hidden tabs are ignored even if a future snapshot includes them.
- Rebuild rather than append on import. IDs use sheet ID and source row; they are provenance locators, not guaranteed permanent identities after sheet row insertion. Outputs replace atomically per file.
- Opening the original form is the whole portal action. No collection of student/financial/case fields; no submissions, emails, entitlement or access changes.
- Source instructions are shown verbatim. No generated summaries of policy or synthetic records in the actual directory.

## Deferred scope and gates

| Area | Required before implementation |
| --- | --- |
| Remaining alert lifecycle | Admin issue publishing and in-app unread notifications now implemented; severity/scope mapping, effective times, expiry, replacement, resolution and operational acknowledgements still need rules |
| Batch collection and refresh | Authorized source contract, IDs, auth, pagination/completeness, category multiplicity, removal semantics and cadence |
| Historical policies and eligibility | Versioned evidence, IST boundaries, variants, caps, EMI/shifts/refunds, activation/expiry; actual provisioning kept separate |
| SOPs and response library | Published versions, pending ZTP, owners; reconcile refund conflicts, missing variants and editorial directions |
| Escalation cases and SLA automation | Authoritative threads/trackers plus L1/L2/L3 conditions and response timings |
| Dispatch and Real Tests | Approved schedules, centre mappings, dispatch source and customer-facing updates |
| Product contents | Approved use case and bundle/component/child contract; current inspection is headers only |
| AI, transcripts, entitlement lookup and analytics | Explicit scope, authorized data, human validation, identity/security model and baseline |
| SSO/shared deployment | Employee/vendor identity lifecycle, groups/roles and private hosting design |
| Private remote | Supported authenticated GitHub creation and unambiguous owner; CLI missing, no GitHub connector exposed |

The announcement store initializes only the tables required for confirmed users/sessions, issues and per-user reads. No n8n workflow, source-refresh worker, speculative eligibility schema or unused future-module scaffold was created. Open questions remain intact; the user-authorized announcement slice is recorded separately in docs/announcements.md.
