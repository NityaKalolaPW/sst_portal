# Render + Vercel + Supabase

Selected by the user on 22–23 December 2026. No use of ChatGPT Sites for the requested deployment.

**Latest status:** The user now reports completing manual Render/Vercel deployment. The GitHub source is NityaKalolaPW/sst_portal, branch main. PW Google login and its SST-only migration are implemented; follow [Google login setup](google-login.md) for the two additional Render variables and the Google Web client's authorized production origin. The earlier preparation status below remains historical; no live Google sign-in or host URL verification has yet been completed by this agent.

## Prepared implementation

Vercel serves the six explicitly selected UI assets from dist/. Its Node gateway forwards only /api/ GET/POST requests to the configured HTTPS Render origin. It preserves same-origin session cookies, replaces any client-supplied proxy secret, forwards the real Origin, bounds request size, refuses redirects and returns sanitized failures. No runtime records or secrets enter the frontend build.

Render runs `deployment.backend:application` under Gunicorn. It requires the private gateway secret, validates the configured Vercel Origin on writes, protects directory/issue data with user sessions and issues Secure/HttpOnly/SameSite=Strict cookies. Admin publication, user provisioning, link reissue and per-user reads retain the existing behavior. Public signup and client-selected admin roles are absent. The first administrator is provisioned only with the configured high-entropy bootstrap token while the user table is empty; remove that token after successful initial access. Later account recovery uses the operator's database access or another administrator.

Supabase is used as PostgreSQL storage, not as a claim that PW Google SSO is connected. The Postgres adapter uses a bounded connection pool, parameterized SQL, verified database TLS, no automatic prepared statements for pooler compatibility, and a fixed limited backend role on every transaction. Its private SST schema is not exposed through the Data API. RLS is enabled and only the named backend role receives policies/grants; browser anon/authenticated roles receive no SST table access. App-user permissions and read-state isolation remain server-enforced.

The user explicitly selected the existing Drip_Automation Supabase project (`hrzdnklcqcbygsvugowk`) for a separate SST schema after the free-project quota prevented new-project creation. Migration `sst_connect_isolated_workspace` is now applied. Its exact original definition remains under deployment/supabase/schema.sql.in; do not rerun or edit that applied definition. Schema setup never runs in HTTP handlers. See deployment/supabase/verification.json for the database audit receipt.

## Current blockers

- Render and Vercel connections are not yet confirmed in this chat. Connection controls have been presented at the user's request; account authorization requires the user's action.
- The user resolved the Supabase capacity blocker by explicitly selecting an isolated schema in Drip_Automation. No project was paused or upgraded. Only the new SST namespace/role/tables and migration bookkeeping were added; existing DRIP objects were not altered by the migration/import.
- The live schema, permissions and imported records are verified. The PostgreSQL adapter's network connection through Render has not yet been exercised: a dedicated limited SST runtime login/connection and the Render account authorization are still needed. Synthetic WSGI tests do not establish that deployment-time connection.
- Render/Vercel URLs, deployment account/project choices and secret values are not configured. No deployment on this stack has occurred.

## Files and settings

| Destination | Configuration |
| --- | --- |
| Vercel | Root repository; vercel.json; Node 22; build `node deployment/vercel/build.cjs`; output dist/ |
| Vercel secrets | SST_API_ORIGIN (Render HTTPS origin), SST_PROXY_SECRET |
| Render | render.yaml; Python; install deployment/requirements.txt; Gunicorn start command; free plan explicitly requested in the blueprint |
| Render secrets | DATABASE_URL (Supabase dashboard pooler string), PUBLIC_APP_ORIGIN (Vercel HTTPS origin), SST_PROXY_SECRET, GOOGLE_CLIENT_ID, GOOGLE_ADMIN_EMAILS. PGSSLROOTCERT is optional |
| Supabase | Drip_Automation project hrzdnklcqcbygsvugowk; isolated sst_connect schema; NOLOGIN sst_connect_backend role; runtime login pending |

Use .env.example for names only. Configure real values through each provider's secret settings; never paste database passwords into source. Persistent backend IPv4 connectivity can use the Supabase shared session pooler string from its Connect panel. The adapter disables automatic prepared statements and also supports a transaction pooler when the exact connection contract requires it. SSL certificates and hostnames are verified against the bundled Supabase database CA (deployment/certs/prod-ca-2021.crt), with an optional explicit PGSSLROOTCERT file override. The system public CA bundle alone does not trust the pooler's Supabase certificate chain.

The Render free-plan blueprint is a pilot default, not an uptime promise. Confirm the actual service selection and any charge before provisioning a paid instance. The bootstrap token and gateway secret must be independently generated random values of at least 32 characters. Bootstrap uses a URL fragment through the existing access-link flow; no password/token is logged. A lost initial sign-in response may require an operator-created recovery link; this is not an enterprise SSO recovery process.

## Remaining release checks

1. Finish Render/Vercel account authorization and select the isolated SST service/project destinations.
2. Configure a dedicated limited SST runtime connection, matching secrets and exact origins; do not reuse DRIP's application credentials.
3. Deploy API and frontend, then verify authenticated two-user behavior and actual PostgreSQL connectivity on their URLs.
4. Complete browser, mobile and keyboard acceptance. These have not been performed in this session.

## Completed database work and isolation audit

The initial schema contains six SST tables with RLS enabled. Browser anon/authenticated roles have no usage on it. The backend role has no login, no RLS bypass, no usage on drip_staging and zero DRIP table grants. Supabase security/performance/health advisors completed with no issues.

The catalog fingerprint taken immediately after the schema migration exactly matched the pre-migration fingerprint for existing non-SST structures and role definitions. A later check differed; investigation found nine Supabase-owned Storage/Realtime functions revised in later transactions, and zero revised DRIP application catalog objects. No attempt was made to alter or roll back those platform functions. The audit receipt records both observations rather than claiming the entire shared project's catalog stayed frozen.

The source-directory JSON and the original issue were imported only into sst_connect.directory/issues, then compared against the originals server-side: both exact-match checks passed. Stored counts are 16 forms, 71 consistent escalation entries and one historical issue. The original publisher label and timestamp are retained without assigning a guessed hosted account; hosted user/read state starts separately. No records were written to DRIP tables, and the local SQLite data remains intact.

## Abandoned earlier experiment

A private Sites prototype was deployed before the user selected this stack. No source contacts or local issue payload was transferred. It remains owner-private and is not the deployment target. This tool session has no unpublish/delete Site action, so do not claim it was removed. The blocked import must not be retried to that destination.

## Primary references checked

- https://render.com/docs/deploy-node-express-app (Render service build/start flow)
- https://vercel.com/docs/functions/runtimes/node-js (Node function runtime)
- https://supabase.com/docs/guides/database/connecting-to-postgres (poolers and TLS)
- https://supabase.com/docs/guides/database/secure-data (server credentials and RLS)
- Package versions verified on PyPI: Gunicorn 27.0.1, Psycopg 3.3.10, psycopg-pool 3.3.4.
