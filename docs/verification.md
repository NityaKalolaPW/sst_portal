# Verification

Validated on 22 December 2026 with Python 3.11.9 and Node 20.20.0. The application has no build step or third-party runtime dependencies.

## Passed

- 16 synthetic-fixture Python tests: form purpose/fill-by/link retention; missing/unsafe/ambiguous links; tracker titles without invented URLs; duplicate categories; section headers/notes/placeholders; name-only and multi-contact values; response conflict and missing variants; deterministic imports; failed-source rejection; honest missing-data state; API projection; static route isolation; traversal/write/Host rejection; API failure states. Follow-up regression tests ensure historical/helper/hidden tabs cannot enter the escalation directory and unexpected fields are excluded from nested API records.
- Python source compilation and browser JavaScript module syntax checks.
- Actual browser search module assertions through Node: case/whitespace normalization, multiple query terms, group/fill-by intersection, contact matching, no-match state and exclusion of blocked records.
- Independent local source comparison against all 16 forms' original names, purposes, fill-by fields and URLs: 7 Agent-filled, 9 Student-filled.
- Actual local HTTP endpoint returns 16 forms and 71 consistent escalation entries. All four disputed rows are absent. Raw payload fields and unpublished responses are excluded.
- Import rerun produces byte-identical directory output; source objects are not mutated. The 13 proposal questions remain verbatim and in order.
- Source data files are ignored by Git; no student records or credentials imported. The source inventory documents every bounded range read.

## Outstanding / blocked

- Visual, responsive browser and assistive-technology validation: browser inventory was empty and an attempt to create the in-app browser returned “Browser is not available: iab”. No claim of screenshot or end-to-end browser validation.
- Destination access/behavior of external forms and trackers was not tested; the app opens the original URLs without submissions.
- Admin issue publishing and per-user notifications are now implemented and tested with separate synthetic users. No production PW SSO, external email/push delivery, source live-sync, eligibility or shared deployment was implemented.
- No private remote: GitHub CLI missing; no GitHub connector exposed; destination owner unspecified. Local repository only.

Reproduce automated checks using the README commands. Local source-derived comparison details are stored in ignored local/verification.json. No test writes to any source system. Follow-up browser inventory still returned no available browsers; use pilot-review.md for the outstanding manual acceptance checks.

## Announcement follow-up

26 Python tests now pass: the original 16 directory/server tests plus 10 announcement-store/HTTP tests. New checks cover two recipients, read isolation, persistent offline history, admin/agent permissions, role spoofing, one-time access and expiry, logout, identity-preserving access reissue, duplicate retry handling, search/unread pagination, source-link/input validation and same-origin request boundaries. Synthetic issues never enter the actual workspace database. All browser JavaScript modules pass syntax checks; source-directory matching tests remain green.

## Render/Vercel preparation — 23 December 2026

31 Python tests pass, including the new Render WSGI transport tests and local admin provisioning regression. Additional Node assertions verify the Vercel gateway's target/path restriction, private-header replacement, origin and cookie forwarding, request limits, redirect rejection and sanitized failures. The frontend build, HTML/JS selector checks, JavaScript syntax and deterministic directory search assertions pass.

The WSGI tests use isolated synthetic SQLite records to verify API behavior. They do **not** validate PostgreSQL client/pooler connectivity. Local Docker's database-test engine was unavailable. Browser validation is still unavailable. Node 20.20.0 ran local checks; the Vercel package explicitly targets Node 22, which must also be verified on deployment.

The initial separate-project creation attempt was rejected by Supabase's free-project quota. The user then explicitly selected Drip_Automation for an isolated SST schema. Its six-table migration and data import are now applied and checked: all SST tables have RLS; browser roles have no SST schema usage; the NOLOGIN backend role has no DRIP schema/table access; native advisors report no issues; the directory and issue exactly match the originals. Before/immediate-after existing-catalog fingerprints matched. A later platform-function change was isolated to nine Supabase-owned Storage/Realtime functions, with zero DRIP application catalog revisions; the receipt documents this limitation. No DRIP table DML was executed by this work.

Render/Vercel releases and the dedicated SST runtime database login/connection remain pending. The production adapter has not yet made a live network connection; the native SQL verification must not be presented as that missing end-to-end test.

## PW Google login follow-up

The user reports manual Render/Vercel deployment. Native inspection confirms an SST runtime LOGIN role now exists and hosted user count was zero before Google login work. The Google migration is applied only within sst_connect; two new RLS tables deny browser-role access. DRIP catalog fingerprints for 581 observed objects match before/after. Native synthetic transaction checks for challenge consumption/replay, identity insertion, allowlist removal and deactivation passed and were rolled back. Advisors report no security/performance/health issues.

41 Python tests now pass, including ten Google identity/transport/configuration tests. The official google-auth verifier is invoked with a fixed audience and bounded transport; unit tests mock Google's response rather than claiming a real identity-provider roundtrip. Browser syntax, selector/search checks, gateway assertions and frontend build pass. The actual Google client, approved admin email, production browser and Render-to-Postgres sign-in still need live acceptance. See google-login.md for exact configuration. Google package pins checked against PyPI: google-auth 2.62.0 and requests 2.34.2.

## Nested Vercel API routing correction

A public deployment check found single-segment `/api/session` working while `/api/auth/config` returned Vercel's NOT_FOUND response. The frontend contained the new Google login UI. The gateway now uses a fixed `api/gateway.js` entry with an explicit `/api/:path*` internal rewrite. Node assertions cover that deployment rule and forwarding nested Google start/sign-in/config, issue-read and user-access URLs without losing their paths. This fixes the missing routing declaration; deployment-time verification is recorded separately from local handler assertions.

## Supabase pooler CA correction

After the routing release, public config returned 200 and Google-enabled true. Login preparation still failed after the pool timeout. The user's Render logs identified `SSL error: certificate verify failed` before database authentication. Native SQL checks confirmed role membership/CONNECT and SST flow-table privileges were present. The adapter's former system-CA default omitted the Supabase database root. It now uses the bundled public provider CA with verify-full, preserving hostname verification and explicit operator CA overrides. No database schema, grants, passwords, shared SSL setting or DRIP data was changed for this fix.

45 Python tests pass, including four TLS trust/override/pool regression checks, plus the Node gateway and frontend checks. A credential-free TLS handshake to the actual configured session-pooler host verified its chain/hostname using the bundled CA and negotiated TLS 1.3. A wrong expected hostname was rejected (verification error 62). The public CA provenance/fingerprint is documented in deployment/certs/README.md. These pre-authentication checks do not prove database credential correctness or actual PW Google sign-in; live login preparation must be checked after Render redeploys.
