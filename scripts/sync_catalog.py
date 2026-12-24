"""Daily public catalog job. Dry-run by default; explicit DB opt-in required."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
from uuid import uuid4

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from src import public_catalog
from src.catalog_sync import CatalogStore, connect, load_snapshot


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--write-db', action='store_true')
    mode.add_argument('--validate-only', type=Path, metavar='EXISTING_SNAPSHOT')
    args = parser.parse_args()
    if args.validate_only:
        _, summary = load_snapshot(args.validate_only)
        print(json.dumps({'status': 'validated', **summary}))
        return 0
    run_id = str(uuid4())
    folder = REPO / 'local' / 'catalog-sync' / (datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ-') + run_id)
    folder.mkdir(parents=True, exist_ok=False)
    db = store = None
    started = False
    try:
        if args.write_db:
            dsn = os.environ.get('SST_CATALOG_DATABASE_URL', '')
            if not dsn:
                raise ValueError('SST_CATALOG_DATABASE_URL is required')
            db = connect(dsn); store = CatalogStore(db)
            store.start(run_id); started = True
        public_catalog.configure(folder)
        public_catalog.discover()
        # Separate discovery warnings from API/pagination failures.
        public_catalog.errors.clear()
        public_catalog.collect()
        batches, summary = load_snapshot(folder)
        if store:
            summary = store.publish(run_id, batches, summary)
        public_catalog.report()
        result = {'runId': run_id, 'status': 'success' if store else 'dry_run', **summary}
        (folder / 'sync-result.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
        print(json.dumps(result))
        return 0
    except Exception as error:
        # Exception messages/DSNs/source bodies must never reach CI logs.
        code = type(error).__name__
        if store and started:
            try: store.fail(run_id, code)
            except Exception: pass
        result = {'runId': run_id, 'status': 'failed', 'errorCode': code}
        (folder / 'sync-result.json').write_text(json.dumps(result), encoding='utf-8')
        print(json.dumps(result), file=sys.stderr)
        return 1
    finally:
        if db: db.close()


if __name__ == '__main__':
    raise SystemExit(main())
