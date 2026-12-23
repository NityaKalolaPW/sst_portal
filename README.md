# SST Connect

**Selected deployment:** Vercel frontend + Render API + Supabase Postgres. The isolated `sst_connect` schema and source-data import are complete in the explicitly selected Drip_Automation database. Render/Vercel account authorization is still pending; no release on those hosts is claimed yet. See [deployment status and setup](docs/deployment.md). The abandoned private Sites experiment received no PW data.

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
- Admin agent provisioning and reissuing private access links in the User access screen. The Render backend also supports deactivation/restoration through its Postgres store.

Source-consistent means consistent with the read directory, not business approval. Form/tracker destination access was not independently tested. This is a snapshot, not live sync.

## Data and handoff

`local/source-snapshots.json` contains bounded connector payloads and metadata. The import script rebuilds `local/directory.json` and `local/review.json` deterministically rather than appending. This machine has the actual source snapshot. A clean clone intentionally contains no internal records and shows an honest unavailable state until an authorized local import is provided. Do not commit or upload `local/`.

For refresh, use an authorized read-only connector: read metadata, then the bounded ranges in [source inventory](docs/source-inventory.md), including CellData hyperlinks/notes. Capture actual observation timestamps and update the local snapshot only after successful reads. No refresh schedule or operational student-row ingestion is configured.

## Verify

```powershell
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

Local repository: `C:\Users\nitya\Documents\PW Work\sst-connect`. No GitHub remote or Render/Vercel release has been created for this repository yet. The original local data remains intact.
