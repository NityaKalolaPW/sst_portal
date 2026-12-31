# Daily public catalog sync

The job reuses the public crawler. It discovers the public PW sitemap/navigation catalog afresh, fetches every reported listing page, validates IDs/counts/freshness and requests public batch detail, plan comparison and demo-content endpoints for each active batch. It upserts source-backed batch fields, teacher names, available schedule fields, plan prices, comparison items, notes and demo titles into the isolated `sst_connect` schema. Demo responses can contain other metadata, so they are processed in memory and not cached; demo URLs and meeting credentials are not persisted. No private session tokens, Apify or AI API are used. Private or app-only batches, unreturned fields and historical checkout prices are outside the public snapshot.

## Run locally

Install the existing pinned `deployment/requirements.txt`. From the repository root:

```powershell
# No database writes; fresh network snapshot under ignored local/catalog-sync/.
python scripts/sync_catalog.py

# Validate an already collected snapshot without network/database writes.
python scripts/sync_catalog.py --validate-only local/crawler-catalog/full-export

# Explicit publish, after setting SST_CATALOG_DATABASE_URL in the process environment.
python scripts/sync_catalog.py --write-db
```

Set `SST_SUPABASE_PROJECT_REF` and `SST_PW_ORG_ID` to the approved project and organization IDs. Use the dedicated `sst_connect_runtime` connection in `SST_CATALOG_DATABASE_URL`. TLS uses the bundled Supabase CA and verify-full. The initial migration is separate from job startup: `deployment/supabase/catalog_sync.sql`. Do not rerun an applied migration.

Migration `sst_connect_public_catalog_sync` was applied on 24 December 2026. The two new tables have RLS; browser roles have no access and the SST backend role has no DRIP table grants. An insert/upsert probe under the SST role succeeded and was rolled back; both new tables remained empty. The existing 3,127-batch snapshot passed the new validator. This does not establish a completed scheduled production crawl or a runtime-credential connection test.

## Enable the repository scheduler

The `.github/workflows/catalog-sync.yml` workflow has a daily 02:15 IST slot and a 04:15 IST recovery slot. A scheduled run skips collection when today's batch and Test Series refresh has already succeeded. Queued runs can still start before 07:00 IST. A later run without a completed refresh fails visibly with `scheduled_window_missed`. A run that publishes batches but fails to refresh Test Series preserves the batch update and reports a partial failure so the recovery slot can retry. Manual **Run workflow** always attempts a refresh and is available at any time. Both triggers require `SST_CATALOG_SYNC_ENABLED=true`.

1. Add Actions secret `SST_CATALOG_DATABASE_URL` using the existing dedicated SST runtime DSN.
2. Check the repository/account Actions allowance and spending limit; this implementation does not guarantee free hosting or runner usage. Keep paid spending disabled if a zero-cost limit is required.
3. Set Actions variable `SST_CATALOG_SYNC_ENABLED=true`, then run the workflow once manually and inspect the result.

The scheduler uses the existing GitHub repository; the frontend/backend remain on Vercel/Render. No paid Render cron service is provisioned. No raw snapshots are uploaded as CI artifacts or committed. The workflow has read-only repository permissions and a 90-minute timeout; it serializes runs. Per-batch detail and plan requests increase runner time and source traffic, so review Actions usage and rate limits after the first run. An interrupted job can leave a `running` database log; its `started_at` indicates staleness. Jobs preserve existing records on validation failure, rollback, timeout or missing source batches. Files on ephemeral CI runners are not durable exports.

## Data and operational status

- `sst_connect.catalog_batches`: batch ID, source metadata, content hash, first/last seen, last changed, last successful observation's run ID.
- `sst_connect.catalog_sync_runs`: start/finish, running/success/failed, sanitized error class, counts and change summary.
- Complete pagination, fresh observations and exact source IDs are required. The crawler rereads only inconsistent groups. If two complete reads agree and show the same batch at distinct listing priorities, the crawler counts the source listing rows and publishes one record per batch ID. Repeated pages, missing rows and unresolved mismatches block publication. The GitHub run summary identifies affected groups and counts.
- A drop exceeding 20% in batch/group/category counts from the last successful run blocks publication for manual review.
- Missing batches remain stored with their previous `last_seen_run`; absence does not imply inactive. Compare against the latest successful run when identifying currently observed records.
- Updates and the success marker share one database transaction/advisory lock. A rerun cannot duplicate batch IDs. A new observation refreshes last-seen even when business fields are unchanged.
- Plan, detail and demo fetches are independent: a failed per-batch fetch retains the previous successful snapshot as `stale`, or shows unavailable if no previous snapshot exists. Summary counts report successful, failed and retained stale observations. Snapshot timestamps are excluded from content-change hashes; price and note changes are included. A first observation of the new teacher, schedule or demo fields forms a baseline, not a change alert.
- The authenticated workspace has a read-only **Batch lookup** screen with search and pagination over the most recent successful public snapshot. Expand a batch for available plan prices, comparison items and notes; stale snapshots are labelled. It shows source-listed fields, last successful sync time, a failed-latest-attempt notice, and a source link. It does not claim enrolment availability or purchase eligibility.
- Home shows recent catalog change alerts to signed-in users. Batch updates compare with the previous successful batch run. Test-series updates compare with the preceding successful test-series collection, which can succeed independently. Alerts show the comparison date and previous and current field values. The first successful collection sets the baseline. Failed fetches and listings absent from the source do not generate removal alerts.
- The public Test Series tab separates NEET passes, IIT JEE passes and exam guides. The crawler checks both exam hubs directly and follows any other public exam hubs linked on PW’s Test Series page. Pass cards are deduplicated by plan ID and use the source price, discount, validity, included benefits and class when published. Guides show the source summary and publication date when available. The tab retains the preceding test-series snapshot when collection fails. GitHub Actions shows both batch and test-series results, and the Batch details page flags an overdue or interrupted refresh.
- The same sync enriches each distinct public exam overview, class page and guide once, up to 80 pages. SST shows source details, comparison tables and documented FAQs separately from what a specific pass includes. Missing detail pages retain their last successful content with a stale label.
- Alerts start with the first successful run after the alert feature is deployed; older snapshots were not retained and cannot be reconstructed. Failed attempts do not replace the latest successful snapshot. Alerts are in-app history without per-user unread tracking or email/push delivery.

Advisors reported informational unused-index notices for the new indexes (expected before the first real run); retain the foreign-key/status lookup indexes. Other findings refer to existing objects and are outside this change. [Unused-index advisor reference](https://supabase.com/docs/guides/database/database-linter?lint=0005_unused_index).

References: [GitHub scheduled workflows](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule), [Supabase RLS](https://supabase.com/docs/guides/database/postgres/row-level-security).

## Production hardening migration

Apply the reviewed additive SST migration before deploying the matching crawler and API. It indexes a generated search document and backfills successful Test Series observations into separate SST tables. Browser queries read the latest eligible snapshot after its parent run succeeds. Older run summaries remain available to operators for review.
