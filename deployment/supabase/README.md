# Supabase schema status

The user explicitly selected the existing Drip_Automation project for a separate SST schema. The migration `sst_connect_isolated_workspace` was applied successfully to project `hrzdnklcqcbygsvugowk` on 23 December 2026.

`schema.sql.in` is the exact initial SQL submitted to that migration, including its original review-only comments. It is retained unchanged as migration evidence. It is now applied: do not run or edit it again. Future changes need a new, inspected migration.

`verification.json` records the before/after catalog fingerprints and post-migration access checks. The existing non-SST schema/table/column/index/constraint/trigger/function/policy definitions and existing non-SST role definitions matched. Supabase migration bookkeeping and new SST objects were excluded from that comparison. No existing DRIP row content was selected or changed by the migration; these fingerprints do not assert that normal concurrent DRIP workflows stopped writing their own data.

The new `sst_connect_backend` role cannot log in, cannot bypass RLS, has no usage on `drip_staging`, and has no DRIP table read/write grants. Browser anon/authenticated roles have no usage on the SST schema. Six SST tables have RLS enabled. Supabase security, performance and health advisors completed with no issues.

The 16 forms, 71 consistent escalation entries and one historical local issue are imported only into SST tables. Full directory JSON and original issue fields match their local originals. The publisher label/time remain intact; local account IDs/read states were not guessed into hosted identities. Hosted users are not provisioned yet.

A later whole-project fingerprint differed because nine Supabase-owned Storage/Realtime functions were revised in separate later transactions. Investigation found zero changed DRIP application catalog objects; the existing non-SST role-definition fingerprint still matched. The receipt retains the original immediate post-migration match and the later platform-function investigation.

A dedicated, limited SST runtime login/connection still needs to be configured for Render after its account connection is available. Do not copy DRIP's application credentials or service-role key into the frontend or reuse its existing app environment.
# PW Google login follow-up

Migration `sst_connect_pw_google_login` is also applied. Its exact definition is `google_login.sql`; do not rerun it. It adds two SST-only RLS tables and their restricted grants without modifying shared Supabase Auth settings. See `google-login-verification.json` and `../../docs/google-login.md` for verification and configuration.
