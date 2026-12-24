# PW Google login

The user selected managed Google Workspace accounts at exactly `pw.live`. A Google Identity Services popup returns an ID token to a same-origin JSON endpoint. Render verifies it using `google-auth` with a fixed Google Web client audience, then normalizes the email with trim/lowercase and requires `email_verified is True` plus an exact `@pw.live` suffix. A mismatching hosted-domain claim is rejected when Google supplies one; the `hd` request option remains a UX hint. Protected Postgres session lookups repeat the exact domain check for linked Google identities. Google credentials and tokens are never written to localStorage, source files, issue records or logs.

The session cookie is `Secure`, `HttpOnly`, host-only (`__Host-`) and `SameSite=None` for browser-managed Google popup/FedCM handoff compatibility. Every state-changing API call still requires the exact production `Origin` and a same-origin request marker at both Vercel and Render.

## Required setup

1. In a Google Cloud project approved for this PW app, open Google Auth Platform and create/select an OAuth client of type **Web application**. Configure the app branding and audience. Use Internal when the project belongs to the PW Workspace organization and the option is available. Otherwise configure the approved external/test audience and any required test users or Workspace app approval before rollout.
2. In **Authorized JavaScript origins**, add the exact stable Vercel production origin, for example `https://YOUR-PROJECT.vercel.app`. Add a custom domain separately if used. There is no callback/redirect URL for this JavaScript popup integration. No Google Client Secret is used.
3. In the existing SST Render service, configure `GOOGLE_CLIENT_ID` with that Web client ID and `GOOGLE_ADMIN_EMAILS` with explicit comma-separated managed `@pw.live` administrator addresses. Never use a wildcard or the literal example addresses from documentation. These are Render variables, not Vercel build variables.
4. Keep Render `PUBLIC_APP_ORIGIN` set to that exact Vercel origin. On Vercel, `SST_PUBLIC_APP_ORIGIN` defaults to `https://sst-connect-ten.vercel.app`; set it to the exact production origin if you use a different Vercel/custom domain. Keep the existing `DATABASE_URL`, `SST_PROXY_SECRET` and Vercel `SST_API_ORIGIN`. Do not change DRIP credentials or any shared Supabase Auth provider/redirect settings.
5. Redeploy the latest `main` commit on Render and Vercel. Existing dashboard commands remain: Render build `pip install -r deployment/requirements.txt`; start `gunicorn deployment.backend:application --bind 0.0.0.0:$PORT --workers 2 --threads 4 --timeout 30`; Vercel build `node deployment/vercel/build.cjs`, output `dist`, root repository, Node 22.
6. Open the configured production origin, click **Continue with Google**, and choose a managed PW account. An allowlisted email receives Admin; every other verified PW identity receives Agent. The Vercel header configuration permits only Google's documented GIS resources in addition to the app's own assets and supports the sign-in popup.

Google Cloud configuration requires an account with permission to configure that project's OAuth client. Code deployment alone cannot create that client authorization. The client ID is public; no Client Secret needs to be copied into either host. Do not paste ID tokens, access links, database passwords or proxy secrets into chat, GitHub issues or screenshots.

## Accounts and authorization

Google subjects, not email addresses or names, identify returning accounts. Existing invite-only users are never silently joined to a Google identity; migration/linking those accounts requires an explicit operator decision. With no hosted users at implementation time, there was no existing hosted identity to link. Historical source issues retain their original author label.

For Google identities, current role resolution checks the configured administrator allowlist on every session lookup. Removing an email from that configuration and redeploying removes its Google admin privilege, including existing sessions on the new deployment. Deactivation revokes active sessions and unused invites; subsequent Google sign-in is denied until restored. A changed Google subject reusing an existing email is held for administrator review rather than inheriting the old account. Sessions last 12 hours; users sign in with Google again after expiry.

When Render Google login is enabled, legacy access-link redemption and creation are disabled, and protected sessions must have a mapped, verified `@pw.live` Google identity. An old unlinked or non-PW session is rejected by the protected-session query. Agents are created when they first sign in with Google; Admin role is controlled by `GOOGLE_ADMIN_EMAILS`. The local preview, which does not enable Google login, retains its private access-link flow.

## Database isolation and checks

Native migration `sst_connect_pw_google_login` adds only `sst_connect.google_identities` and `sst_connect.google_login_flows`, with RLS and grants only to the existing NOLOGIN backend role. It is applied already; do not rerun deployment/supabase/google_login.sql. Shared Supabase Auth configuration and `drip_staging` were not modified. The DRIP catalog fingerprint (581 observed table/column/constraint/index/function/policy/trigger items) matched before and after. A native transaction exercised flow consumption/replay rejection, identity insertion, role calculation and disabled-user checks, then rolled its synthetic records back.

The automated Python suite covers domain/hosted-domain verification, verified-email enforcement, audience/issuer checks, malformed credentials, maintained-verifier delegation, explicit admin selection, Origin/header boundaries, browser binding, nonce expiry/replay, session cookies and returning/disabled accounts. Token issuance, Google's UI, authorized-origin configuration and real Render PostgreSQL connectivity still need the live acceptance check. No successful real PW Google sign-in is claimed.

## Troubleshooting

| Message | Check |
| --- | --- |
| Google sign-in is not configured | Set both Render Google variables and redeploy. |
| Google login configuration is incomplete | Use a Web client ID ending in `.apps.googleusercontent.com` and explicit `@pw.live` admin emails. |
| origin_mismatch / client unavailable | Google Authorized JavaScript origins must exactly include the browser's current production origin. Check audience/test users and Workspace app restrictions. |
| Use your managed @pw.live account | Personal Gmail, other domains, unverified email and unmanaged accounts without the exact Google `hd` claim are rejected. |
| Sign-in expired or already used | Click Retry Google sign-in; challenges expire in ten minutes and successful challenges are single-use. Multiple tabs may replace the challenge. |
| Workspace service temporarily unavailable | Inspect sanitized Render logs and the SST runtime database connection/TLS. Do not change DRIP credentials or disable TLS. |

For `SSL error: certificate verify failed` in the pool connection logs, deploy the release containing the bundled Supabase database CA. The adapter uses `deployment/certs/prod-ca-2021.crt` automatically with hostname verification. Leave `PGSSLROOTCERT` unset unless deliberately supplying a valid replacement CA file; an old system-CA override must be removed or corrected. This changes only the SST client's trust configuration and requires no Supabase schema, SSL-enforcement toggle or password changes.

References: [Google setup and browser headers](https://developers.google.com/identity/gsi/web/guides/get-google-api-clientid), [server token verification and hosted domains](https://developers.google.com/identity/gsi/web/guides/verify-google-id-token).

## Browser button recovery

Google button initialization opts into Google's supported FedCM button mode for compatible Chrome browsers; automatic account selection is disabled. Other browsers use the Google library's supported behaviour. The official `click_listener` shows chooser instructions immediately, with retry guidance after 20 seconds if no credential arrives. This timer reports a possible blocked/dismissed chooser, not a confirmed root cause. The sign-in challenge is hidden before its server expiry and a fresh challenge is obtained on retry. The Google credential still goes through the existing server verifier, managed-domain and single-use nonce checks.

The production COOP header was verified as `same-origin-allow-popups`. No authenticated browser session was available to reproduce the user's device failure; a real Google sign-in remains a manual acceptance check. [Google FedCM button and click listener reference](https://developers.google.com/identity/gsi/web/reference/js-reference).
