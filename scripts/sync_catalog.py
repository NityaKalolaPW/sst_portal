"""Daily public catalog job. Dry-run by default; explicit DB opt-in required."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
from uuid import uuid4
from urllib.parse import urlsplit

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from src import public_catalog
from src.catalog_schedule import scheduled_refresh
from src.catalog_sync import CatalogStore, configured_org, configured_project, connect, load_snapshot


def write_health_summary(result):
    destination = os.environ.get('GITHUB_STEP_SUMMARY')
    if not destination:
        return
    labels = {
        'status':'Batch sync', 'errorCode':'Failure reason', 'testSeriesStatus':'Test series',
        'testSeriesEntries':'Test series entries', 'activeBatches':'Active batches',
        'testSeriesDetailPages':'Test series detail pages','testSeriesDetailFailures':'Test series details unavailable',
        'recoveredGroups':'Listing groups recovered', 'duplicateListingRows':'Confirmed duplicate listings merged',
        'planSnapshotsUnavailable':'Plan refreshes unavailable',
        'detailSnapshotsUnavailable':'Batch detail refreshes unavailable',
        'freeContentSnapshotsUnavailable':'Demo refreshes unavailable', 'alerts':'Batch change alerts',
    }
    try:
        with open(destination, 'a', encoding='utf-8') as report:
            report.write('## PW catalog sync\n\n')
            for key, label in labels.items():
                if key in result:
                    report.write(f'- {label}: {result[key]}\n')
            for group in result.get('paginationIssues', []):
                report.write(f'- Group `{group["groupId"]}`: {group["reason"]} '
                             f'({group["rows"]} rows, {group["unique"]} unique, {group["expected"]} expected)\n')
    except OSError:
        print('Catalog health summary could not be written', file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--write-db', action='store_true')
    mode.add_argument('--validate-only', type=Path, metavar='EXISTING_SNAPSHOT')
    parser.add_argument('--scheduled', action='store_true', help='Skip a completed daily refresh and enforce the scheduled start window')
    args = parser.parse_args()
    if args.scheduled and not args.write_db:
        parser.error('--scheduled requires --write-db')
    if args.validate_only:
        _, summary = load_snapshot(args.validate_only)
        print(json.dumps({'status': 'validated', **summary}))
        return 0
    run_id = str(uuid4())
    folder = REPO / 'local' / 'catalog-sync' / (datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ-') + run_id)
    folder.mkdir(parents=True, exist_ok=False)
    db = store = None
    started = False
    test_status = {}
    stage = 'database_configuration'
    try:
        configured_org()
        configured_project()
        if args.write_db:
            dsn = os.environ.get('SST_CATALOG_DATABASE_URL', '')
            if not dsn:
                raise RuntimeError('secret_missing')
            db = connect(dsn); store = CatalogStore(db)
            if args.scheduled:
                decision = scheduled_refresh(store, datetime.now(timezone.utc))
                if decision == 'already_fresh':
                    print('::notice::Batch and Test Series refresh already completed today (IST).')
                    write_health_summary({'status':'already_fresh', 'testSeriesStatus':'ok'})
                    return 0
                if decision == 'outside_window':
                    print('::error::Scheduled start missed 02:15–07:00 IST and no complete refresh exists today.')
                    write_health_summary({'status':'failed', 'errorCode':'scheduled_window_missed'})
                    return 1
            store.start(run_id); started = True
        stage = 'public_catalog_discovery'
        public_catalog.configure(folder)
        try:
            test_series = public_catalog.collect_test_series()
        except Exception as error:
            test_series = {'status':'unavailable'}
            print(f'::warning::TEST_SERIES unavailable error_type={type(error).__name__}', flush=True)
        else:
            print(f'TEST_SERIES entries={len(test_series["items"])}', flush=True)
        test_status = {'testSeriesStatus':test_series['status'], 'testSeriesEntries':len(test_series.get('items', [])),
                       'testSeriesDetailPages':len(test_series.get('pageDetails', {})),
                       'testSeriesDetailFailures':len(test_series.get('detailFailures', []))}
        if store:
            stage = 'test_series_publication'
            store.publish_test_series(run_id, test_series)
        stage = 'public_catalog_discovery'
        public_catalog.discover()
        # Separate discovery warnings from API/pagination failures.
        public_catalog.errors.clear()
        stage = 'public_catalog_collection'
        public_catalog.collect()
        stage = 'snapshot_validation'
        batches, summary = load_snapshot(folder)
        stage = 'plan_collection'
        plan_results = public_catalog.collect_plan_snapshots(list(batches))
        stage = 'detail_collection'
        detail_results = public_catalog.collect_detail_snapshots(list(batches))
        stage = 'free_content_collection'
        free_results = public_catalog.collect_free_content_snapshots(list(batches))
        for bid, batch in batches.items():
            batch['planSnapshot'] = plan_results[bid]
            batch['detailSnapshot'] = detail_results[bid]
            batch['freeContentSnapshot'] = free_results[bid]
        summary['planSnapshotsAvailable'] = sum(p['status'] == 'ok' for p in plan_results.values())
        summary['planSnapshotsUnavailable'] = len(plan_results) - summary['planSnapshotsAvailable']
        summary['detailSnapshotsAvailable'] = sum(p['status'] == 'ok' for p in detail_results.values())
        summary['detailSnapshotsUnavailable'] = len(detail_results) - summary['detailSnapshotsAvailable']
        summary['freeContentSnapshotsAvailable'] = sum(p['status'] == 'ok' for p in free_results.values())
        summary['freeContentSnapshotsUnavailable'] = len(free_results) - summary['freeContentSnapshotsAvailable']
        if store:
            stage = 'database_publication'
            summary = store.publish(run_id, batches, {**summary, **test_status})
        partial = args.scheduled and test_series['status'] != 'ok'
        result = {'runId': run_id, 'status': 'success' if store else 'dry_run', **summary, **test_status}
        if partial:
            result.update(status='partial', errorCode='test_series_unavailable')
        (folder / 'sync-result.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
        print(json.dumps(result))
        write_health_summary(result)
        if partial:
            print('::error::Batches published, but Test Series refresh failed. The next scheduled slot can retry.')
            return 1
        return 0
    except Exception as error:
        # Exception messages/DSNs/source bodies must never reach CI logs.
        detail = str(error)
        safe_reasons = {
            'Invalid SST_PW_ORG_ID': 'invalid_pw_org_configuration',
            'Invalid SST_SUPABASE_PROJECT_REF': 'invalid_supabase_project_configuration',
            'Use the dedicated SST runtime connection for the confirmed project': 'runtime_dsn_user_or_project_mismatch',
            'Discovery is incomplete': 'discovery_incomplete',
            'Unexpected source discovery failure; review before publishing': 'new_source_discovery_gap',
            'Collection has errors, conflicts, or insufficient coverage': 'collection_incomplete_or_conflicting',
            'Missing pagination limit': 'missing_page_limit',
            'Missing pagination page': 'missing_pagination_page',
            'Invalid batch rows': 'invalid_batch_rows',
            'Source count mismatch or repeated page': 'source_count_mismatch_or_duplicate_page',
            'Batch identity coverage mismatch': 'batch_identity_coverage_mismatch',
            'Invalid batch identity': 'invalid_batch_identity',
            'Snapshot is stale or has invalid observation times': 'snapshot_stale_or_invalid_time',
            'Unexpected source organization': 'unexpected_source_organization',
            'No active batches; refusing empty publication': 'no_active_batches',
            'Coverage dropped over 20%; existing inventory preserved for review': 'coverage_drop_over_20_percent',
        }
        reason = safe_reasons.get(detail)
        code = reason or {
            'database_configuration': 'database_secret_or_connection_failed',
            'test_series_publication': 'test_series_publication_failed',
            'public_catalog_discovery': 'public_catalog_discovery_failed',
            'public_catalog_collection': 'public_catalog_collection_failed',
            'snapshot_validation': 'snapshot_validation_failed',
            'plan_collection': 'plan_collection_failed',
            'detail_collection': 'detail_collection_failed',
            'free_content_collection': 'free_content_collection_failed',
            'database_publication': 'database_publication_failed',
        }.get(stage, type(error).__name__)
        if store and started:
            try: store.fail(run_id, code)
            except Exception: pass
        result = {'runId': run_id, 'status': 'failed', 'errorCode': code, **test_status}
        audit_path = folder / 'collection-audit.json'
        if audit_path.exists():
            audit = json.loads(audit_path.read_text(encoding='utf-8'))
            if audit.get('paginationIssues'):
                result['paginationIssues'] = audit['paginationIssues'][:15]
        if code == 'new_source_discovery_gap':
            try:
                discovery = json.loads((folder / 'discovery.json').read_text(encoding='utf-8'))
                result['discoveryGaps'] = [
                    {'path': urlsplit(str(entry.get('item', ''))).path,
                     'error': entry.get('error'), 'status': entry.get('status')}
                    for entry in discovery.get('errors', [])
                ]
            except Exception:
                result['discoveryGaps'] = 'details_unavailable'
        (folder / 'sync-result.json').write_text(json.dumps(result), encoding='utf-8')
        print(json.dumps(result), file=sys.stderr)
        write_health_summary(result)
        return 1
    finally:
        if db: db.close()


if __name__ == '__main__':
    raise SystemExit(main())
