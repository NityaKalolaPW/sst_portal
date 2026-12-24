# SST Connect

**Selected deployment:** Vercel frontend + Render API + Supabase Postgres. Code is on [GitHub](https://github.com/NityaKalolaPW/sst_portal), and the user reports completing manual deployment. The isolated `sst_connect` schema and source-data import are verified in Drip_Automation. Managed `@pw.live` Google login is implemented; complete the [Google client and Render configuration](docs/google-login.md) before using it. Live provider/browser sign-in has not yet been verified here.

Local workspace for PW Student Support Team: a source-backed read-only directory and admin-published issues with per-user notifications. The broader product proposal remains a stakeholder-review draft.

## Run

Python 3.11+ is the only runtime dependency. SQLite is included with Python for local announcements and sessions; no package installation, separate database service, API key or paid service is needed.

```powershell
cd "C:\Users\nitya\Documents\PW Work\sst-connect"
python scripts/import_sources.py
python server.py
```

After starting the server, open [local preview](http://127.0.0.1:8765). Stop with Ctrl+C. The local server binds only to 127.0.0.1; this is separate from the Render deployment entry point.

## Implemented

- 16 source-backed forms: 7 Batch and 9 ECOM; 7 Agent-filled and 9 Student-filled. Exact source purposes, URLs and fill-by mappings retained.
- 71 source-consistent escalation entries across academic categories, languages, boards, products, Tech and ECOM. Four ambiguous rows held for review.
- Search over names, purposes, contacts and notes; group/fill-by filters; original source tab/row links, observation timestamps and keyboard-friendly details.
- Source snapshots, real contacts and all 43 response topics stay in ignored local files. Response publication is deferred.
- Admin issue publishing, persistent shared issue history, individual read/unread notifications, issue search and unread filtering. Publishing is protected by server-side admin roles; see [access setup and notification behavior](docs/announcements.md).
- Admin user access management. Hosted Google mode creates Agent accounts on first verified `@pw.live` sign-in, assigns Admin only through the Render email allowlist, and supports deactivation/restoration. Local preview retains private access links.
- Managed PW Google sign-in with server-verified identity, single-use browser challenges, stable Google subject mapping, automatic Agent accounts and an explicit administrator email allowlist. Returning users keep the same account and notification history. This is enabled on the Render entry point; the loopback preview retains private access links.

Source-consistent means consistent with the read directory, not business approval. Form/tracker destination access was not independently tested. This is a snapshot, not live sync.

## Data and handoff

`local/source-snapshots.json` contains bounded connector payloads and metadata. The import script rebuilds `local/directory.json` and `local/review.json` deterministically rather than appending. This machine has the actual source snapshot. A clean clone intentionally contains no internal records and shows an honest unavailable state until an authorized local import is provided. Do not commit or upload `local/`.

For refresh, use an authorized read-only connector: read metadata, then the bounded ranges in [source inventory](docs/source-inventory.md), including CellData hyperlinks/notes. Capture actual observation timestamps and update the local snapshot only after successful reads. No refresh schedule or operational student-row ingestion is configured.

## Verify

```powershell
python -m pip install -r deployment/requirements.txt
python -m unittest discover -s tests -v
python scripts/check.py
```

Node 20.20.0 was used for JavaScript verification; Node is not required to run the app. No build/bundler is needed. Tests use synthetic inline fixtures without calling source systems. See [verification](docs/verification.md), including the outstanding browser check.

## Documentation

- [Source inventory and exact reviewed ranges](docs/source-inventory.md)
- [Requirements traceability](docs/requirements-traceability.md)
- [Data-quality register](docs/data-quality-issues.md)
- [Original questions and decisions needed](docs/open-decisions.md)
- [Implementation plan and engineering choices](docs/implementation-plan.md)
- [Local pilot review checklist](docs/pilot-review.md)
- [Admin issues, notifications and local user access](docs/announcements.md)

Local repository: `C:\Users\nitya\Documents\PW Work\sst-connect`. GitHub branch: `main`. The original local data remains intact; production records remain behind authenticated API access.
