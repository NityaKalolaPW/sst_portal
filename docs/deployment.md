# Hosted deployment

The user explicitly requested deployment on any suitable platform. A new owner-private Sites project was created using Cloudflare Workers and a new D1 database. No unrelated infrastructure or existing project's database was reused.

- Live URL: https://sst-connect-workspace.it-2-8261.chatgpt.site
- Project: appgprj_6b2a8062d13c8191b64205df93074e5e
- Deployment: appgdep_6b2a83cc02108191ba561bd51513ca90
- Source commit: 4c1255a3af7d8bae46f598ae862e9521e74be050
- Native deployment status: succeeded, 22 December 2026.
- Hosted checkout: C:/Users/nitya/Documents/PW Work/sst-connect-hosted.
- Verified access: custom audience with the owner only; no groups or additional viewers.
- Verified persistent DB binding: DB. Tables: users, issues, issue_reads, directory, access_audit.

## What is deployed

The responsive workspace, protected directory API, admin-only issue publication, persistent announcements/read states, unread notifications, issue search/history, and administrator membership management. The hosted backend uses platform-verified ChatGPT identity. Runtime configuration derives the initial admin from the verified Site owner's email rather than the first arbitrary visitor. PW Google SSO is not configured.

The owner can add agent sign-in emails, deactivate/restore app membership and import a prepared directory. App membership and Site viewer sharing are separate; adding membership sends no email and does not broaden Site access. No team members were invented or automatically invited.

## Data transfer status

The local data set contains 16 forms, 71 consistent escalation entries and 1 existing local issue. These remain local pending explicit transfer approval. The hosted directory/feed therefore starts empty. Source contacts, payloads and issue text were not embedded in the source repository, build assets or schema migrations.

Automatic approval review rejected the attempted transfer to the hosted Site because general deployment authorization did not specifically authorize exporting this internal payload to that destination. A request for explicit approval naming the payload and destination was presented to the user. Do not retry through a workaround or alternate tool until that approval is received.

The prepared migration preserves source tab/row references, exact form instructions and the existing issue's original text, timestamp and publisher label. Original local user IDs/read states cannot be mapped reliably to hosted identities and are not guessed. The original SQLite database remains unchanged.

## Verification

43 hosted Worker assertions passed against isolated real SQLite through a D1 adapter: server role checks, membership, source projection/import, source-tab preservation, broadcasts, read isolation, retry idempotence, search/pagination, deactivation, history import and same-origin protection. Module syntax, ordered schema application and HTML selector wiring passed. Deployment success and DB bindings/tables were confirmed through native Sites tools.

No browser was available for visual/end-to-end browser validation. No email/push delivery, PW SSO, batch integrations, entitlement checks, live dispatch/test data or unresolved policy publication is claimed.
