# Production release checklist

SST connects through Vercel and Render to the isolated SST schema in Drip_Automation. Render Free can spin down after 15 minutes of inactivity and take about a minute to start. Select an always-on service before committing to a production SLA. [Render Free limits](https://render.com/docs/free)

1. Obtain isolation sign-off for the shared Supabase project. The database instance, compute limits and backups are shared with DRIP. Review the dedicated SST runtime role, SST schema grants, RLS, staging validation and rollback order with the owner. Review the additive migration in deployment/supabase/catalog_production_hardening.sql and apply it before releasing its dependent code. Coordinate the cutover outside a running catalog sync so the migration backfill captures the latest successful snapshot.
2. Set Render DATABASE_URL, GOOGLE_CLIENT_ID, GOOGLE_ADMIN_EMAILS, PUBLIC_APP_ORIGIN and SST_PROXY_SECRET. Set Vercel SST_PUBLIC_APP_ORIGIN, SST_API_ORIGIN and the same SST_PROXY_SECRET. Remove obsolete Render bootstrap variables. Set the GitHub Actions variables SST_SUPABASE_PROJECT_REF and SST_PW_ORG_ID using the approved values for this environment. Existing provider settings and public source access require owner confirmation. [Google setup](google-login.md) [Crawler setup](catalog-sync.md)
3. Deploy the reviewed Vercel and Render revision together. Verify managed PW login, callback and session refresh in a browser. Verify authorized reads and writes against live Postgres with approved test accounts and confirm keyboard and accessibility acceptance. [Verification](verification.md)

## Rotate the Vercel to Render proxy secret

Generate a new random secret of at least 32 characters. Use each provider's secret manager to stage the same value. Coordinate the two redeployments in a maintenance window because the gateway and API accept one shared value and requests can return 403 while they differ. Verify the workspace sign-in configuration and an authorized session through Vercel. If either deploy fails, restore the matching previous value on both services. Keep secret values out of logs, URLs and deployment notes.

## Edge limits

In the Vercel project Firewall, configure fixed-window rules by source IP. Match POST /api/auth/google/start and /api/auth/google/complete for auth traffic and GET /api/batches and /api/test-series for search. Review plan charges before applying the rules. Measure pilot traffic first, especially users who share an office IP, and agree limits with the owner. Verify that bursts receive 429 while a normal sign-in, search and retry succeed. [Vercel WAF rate limits](https://vercel.com/docs/vercel-firewall/vercel-waf/rate-limiting)

## SST maintenance

Run python scripts/cleanup_sst.py from an authorized operator environment with SST_CATALOG_DATABASE_URL and SST_SUPABASE_PROJECT_REF configured for the dedicated SST runtime role. It reports counts of expired sessions, Google login challenges and unused expired invite credentials removed. Set the maintenance cadence during operational review.
