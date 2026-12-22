# SST Connect

Local read-only directory for PW Student Support Team, using the supplied prototype for visual reference and the linked sheets for evidence. The broader product proposal remains a stakeholder-review draft.

## Run

Python 3.11+ is the only runtime dependency. No package installation, database, API key or paid service is needed.

```powershell
cd "C:\Users\nitya\Documents\PW Work\sst-connect"
python scripts/import_sources.py
python server.py
```

Open [local preview](http://127.0.0.1:8765). The preview was started in this session. Stop with Ctrl+C. The server binds only to 127.0.0.1; this is not production authentication.

## Implemented

- 16 source-backed forms: 7 Batch and 9 ECOM; 7 Agent-filled and 9 Student-filled. Exact source purposes, URLs and fill-by mappings retained.
- 71 source-consistent escalation entries across academic categories, languages, boards, products, Tech and ECOM. Four ambiguous rows held for review.
- Search over names, purposes, contacts and notes; group/fill-by filters; original source tab/row links, observation timestamps and keyboard-friendly details.
- Source snapshots, real contacts and all 43 response topics stay in ignored local files. Response publication is deferred.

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

Local repository: `C:\Users\nitya\Documents\PW Work\sst-connect`. No remote created: GitHub CLI is absent, no GitHub connector is exposed, and a destination owner was not specified. Nothing has been published.
