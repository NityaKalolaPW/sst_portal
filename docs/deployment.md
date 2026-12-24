# Deployment status

Current requested stack: **Vercel frontend, Render API, Supabase Postgres**.

The user has deployed Vercel and Render and authorized pushes to `NityaKalolaPW/sst_portal`. Vercel is serving the app; public health and Google-login configuration endpoints respond. Login after sign-out is under investigation: Render logs show `/api/auth/google/start` returning 403 before Google callback. This release checks the exact production origin in the Vercel gateway and supplies the backend's same-origin marker only after that check. The login callback also verifies the resulting session cookie before switching to the workspace.

The catalog sync workflow's latest public run (#6, commit `7311989`) completed successfully. The local snapshot validated 3,127 active batches across 200 groups. Known dead listing URLs and school-prep redirects are retained as warnings. The `sst_connect` schema and initial source-data import are verified in the selected Drip_Automation Supabase project.

Read [the current setup, verification limits and blockers](render-vercel-supabase.md). The earlier private Sites experiment is abandoned, received no local PW data and is not the selected deployment.
