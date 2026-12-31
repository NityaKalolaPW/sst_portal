"""Validation and atomic SST-only persistence for the public batch inventory."""
from datetime import datetime, timezone, timedelta
from hashlib import sha256
from pathlib import Path
import json
import os
import re

def configured_org():
    value = os.environ.get('SST_PW_ORG_ID','')
    if not re.fullmatch(r'[0-9a-f]{24}',value):
        raise ValueError('Invalid SST_PW_ORG_ID')
    return value


def configured_project():
    value = os.environ.get('SST_SUPABASE_PROJECT_REF','')
    if not re.fullmatch(r'[a-z0-9]{20}',value):
        raise ValueError('Invalid SST_SUPABASE_PROJECT_REF')
    return value

EXPECTED_REDIRECT_PATHS = {
    '/school-prep/class-11/batches', '/school-prep/class-12/batches',
}


def expected_obsolete_listing(error):
    """Ignore dead sitemap listing URLs and the two known school-prep redirects.

    Every discovered category ID is still queried and its complete pagination is
    still required below. A timeout, server error or malformed sitemap is fatal.
    """
    from urllib.parse import urlsplit
    path = urlsplit(str(error.get('item', ''))).path
    return ((error.get('error') == 'HTTPError' and error.get('status') == 404
             and path.endswith('/batches'))
            or (error.get('error') == 'ValueError' and error.get('status') is None
                and path in EXPECTED_REDIRECT_PATHS))


def distinct_duplicate_listings(group):
    """Count repeated batch IDs only when their listing priorities differ."""
    by_batch = {}
    for page in group['pages'].values():
        priorities = page.get('priorities', [])
        if len(priorities) != len(page['ids']):
            return 0
        for bid, priority in zip(page['ids'], priorities):
            by_batch.setdefault(bid, []).append(priority)
    duplicates = [priorities for priorities in by_batch.values() if len(priorities) > 1]
    if any(any(type(priority) is not int for priority in positions)
           or len(set(positions)) != len(positions) for positions in duplicates):
        return 0
    return sum(len(positions)-1 for positions in duplicates)


def pagination_issue(group):
    pages, expected, limit = group['pages'], group['expected'], group['limit']
    if expected and not limit:
        return 'Missing pagination limit'
    count = max(1, (expected + limit - 1) // limit) if limit else 1
    if set(pages) != {str(page) for page in range(1, count + 1)}:
        return 'Missing pagination page'
    if any(page['rows'] != page['validIds'] or page['validIds'] != len(page['ids']) for page in pages.values()):
        return 'Invalid batch rows'
    ids = [bid for page in pages.values() for bid in page['ids']]
    if len(ids) != expected or any(page.get('expected', expected) != expected or page.get('limit', limit) != limit
                                   for page in pages.values()):
        return 'Source count mismatch or repeated page'
    repeated = expected - len(set(ids))
    if repeated and not (group.get('duplicateListingsVerified') == repeated == distinct_duplicate_listings(group)):
        return 'Source count mismatch or repeated page'
    return None


def load_snapshot(folder, now=None, minimum_groups=10):
    from src.public_catalog import normalized_batch
    folder = Path(folder)
    read = lambda name: json.loads((folder / name).read_text(encoding='utf-8'))
    discovery, audit = read('discovery.json'), read('collection-audit.json')
    groups, records = read('groups.json'), read('listing-batches.json')
    now = now or datetime.now(timezone.utc)
    organization = configured_org()
    if not discovery.get('categories') or discovery.get('unvisitedListingPaths') or discovery.get('sitemapErrors'):
        raise ValueError('Discovery is incomplete')
    if any(not expected_obsolete_listing(e) for e in discovery.get('errors', [])):
        raise ValueError('Unexpected source discovery failure; review before publishing')
    if audit.get('conflicts') or len(groups) < minimum_groups:
        raise ValueError('Collection has errors, conflicts, or insufficient coverage')
    observed = set()
    for group in groups.values():
        if issue := pagination_issue(group):
            raise ValueError(issue)
        observed.update(bid for page in group['pages'].values() for bid in page['ids'])
    if audit.get('errors'):
        raise ValueError('Collection has errors, conflicts, or insufficient coverage')
    if observed != set(records) or not records:
        raise ValueError('Batch identity coverage mismatch')
    active = {}
    for bid, record in records.items():
        batch = record['batch']
        stamp = datetime.fromisoformat(record['observedAt'].replace('Z', '+00:00'))
        if not re.fullmatch(r'[0-9a-f]{24}', bid) or batch.get('_id') != bid or not batch.get('name'):
            raise ValueError('Invalid batch identity')
        if stamp.tzinfo is None or not timedelta(minutes=-5) <= now - stamp <= timedelta(hours=24):
            raise ValueError('Snapshot is stale or has invalid observation times')
        if batch.get('organizationId') != organization:
            raise ValueError('Unexpected source organization')
        if batch.get('status') == 'Active':
            normalized = normalized_batch(record)
            normalized['catalogCategories'] = sorted({
                str(groups[gid].get('pageSlug') or groups[gid].get('name') or gid)
                for gid in record.get('groups', []) if gid in groups
            })
            active[bid] = normalized
    if not active:
        raise ValueError('No active batches; refusing empty publication')
    return active, {'activeBatches': len(active), 'groups': len(groups),
                    'categoryQueries': len(discovery['categories']), 'recoveredGroups': audit.get('recoveredGroups', 0),
                    'duplicateListingRows': sum(group.get('duplicateListingsVerified', 0) for group in groups.values()),
                    'discoveryWarnings': discovery.get('errors', []),
                    'scope': 'reachable public catalog; exact source status Active'}


def check_baseline(summary, previous):
    if previous and any(summary[key] < previous[key] * .8 for key in ('activeBatches', 'groups', 'categoryQueries')):
        raise ValueError('Coverage dropped over 20%; existing inventory preserved for review')


def ordered_records(records):
    return sorted(records,key=lambda record:json.dumps(record,sort_keys=True,ensure_ascii=False,default=str))


def normalize_schedules(value):
    if isinstance(value,dict):
        return {key:ordered_records(item) if key == 'schedules' and isinstance(item,list)
                else normalize_schedules(item) for key,item in value.items()}
    if isinstance(value,list):
        return [normalize_schedules(item) for item in value]
    return value


def payload_hash(payload):
    content = {k: v for k, v in payload.items() if k not in ('sourceObservedAt', 'sourceUrl')}
    if isinstance(content.get('planSnapshot'), dict):
        content['planSnapshot'] = {k:v for k,v in content['planSnapshot'].items() if k != 'observedAt'}
    if isinstance(content.get('detailSnapshot'), dict):
        detail = {k:v for k,v in content['detailSnapshot'].items() if k != 'observedAt'}
        if isinstance(detail.get('data'), dict):
            detail['data'] = {k:v for k,v in detail['data'].items() if k not in ('sourceObservedAt','sourceUrl')}
        if isinstance(detail.get('sections'), dict):
            detail['sections'] = {k:v for k,v in detail['sections'].items() if k != 'descriptionBlocks'}
        content['detailSnapshot'] = normalize_schedules(detail)
    if isinstance(content.get('freeContentSnapshot'), dict):
        content['freeContentSnapshot'] = {k:ordered_records(v) if k == 'items' and isinstance(v,list) else v
                                          for k,v in content['freeContentSnapshot'].items() if k != 'observedAt'}
    if 'groups' in content:
        content['groups'] = sorted(set(content['groups']))
    return sha256(json.dumps(content, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def preserve_failed_snapshot(payload, previous, key, data_key, data_type):
    current = payload.get(key)
    prior = previous.get(key) if isinstance(previous, dict) else None
    if isinstance(current, dict) and current.get('status') == 'unavailable' and isinstance(prior, dict) and isinstance(prior.get(data_key), data_type):
        return {**payload, key: {**prior, 'status':'stale'}}, True
    return payload, False


def preserve_failed_plan(payload, previous):
    return preserve_failed_snapshot(payload, previous, 'planSnapshot', 'plans', list)


IGNORED_CHANGE_FIELDS = {'sourceObservedAt', 'sourceUrl', 'observedAt', 'createdAt',
                         'updatedAt', 'approvalStatus', 'commercialEffectiveFrom', 'descriptionBlocks'}


def comparable_snapshot(payload):
    # Snapshot health and crawl timestamps are not changes to batch information.
    result = {k:v for k,v in payload.items() if k not in IGNORED_CHANGE_FIELDS
              and k not in ('planSnapshot', 'detailSnapshot', 'freeContentSnapshot')}
    if isinstance(result.get('groups'), list):
        result['groups'] = sorted(set(result['groups']))
    return result


def batch_changes(previous, current):
    changes = []
    def bounded(value):
        text = json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
        return {'value': value, 'truncated': False} if len(text) <= 2000 else {'value': text[:2000], 'truncated': True}
    def walk(before, after, path):
        if isinstance(before, dict) and isinstance(after, dict):
            for key in sorted(set(before) | set(after)):
                if key in IGNORED_CHANGE_FIELDS:
                    continue
                walk(before.get(key), after.get(key), f'{path}.{key}' if path else key)
        elif before != after:
            changes.append({'field':path, 'before':bounded(before), 'after':bounded(after)})
    walk(comparable_snapshot(previous), comparable_snapshot(current), '')
    for key, data_key in (('planSnapshot','plans'), ('detailSnapshot','data')):
        old, new = previous.get(key), current.get(key)
        # Never infer removals from a failed request or from a newly introduced data source.
        if not isinstance(old, dict) or not isinstance(new, dict) or new.get('status') != 'ok' or old.get('status') not in ('ok','stale'):
            continue
        if data_key not in old or data_key not in new:
            continue
        if key == 'planSnapshot':
            def keyed(plans):
                if not isinstance(plans, list): return None
                keys = [p.get('_id') or p.get('planId') for p in plans if isinstance(p, dict)]
                return {k:v for k,v in zip(keys,plans)} if len(keys) == len(plans) and all(isinstance(k,str) and k for k in keys) and len(set(keys)) == len(keys) else None
            left, right = keyed(old[data_key]), keyed(new[data_key])
            walk(left if left is not None else old[data_key], right if right is not None else new[data_key], 'plans')
            walk(old.get('comparisonTable'), new.get('comparisonTable'), 'planComparison')
            walk(old.get('tableType'), new.get('tableType'), 'planTableType')
        else:
            walk(normalize_schedules(old[data_key]), normalize_schedules(new[data_key]), 'details')
            if isinstance(old.get('sections'),dict) and isinstance(new.get('sections'),dict):
                left, right = (dict(snapshot['sections']) for snapshot in (old, new))
                for sections in (left, right):
                    subjects = sections.get('subjects')
                    if not isinstance(subjects,list):
                        continue
                    names = [subject.get('name') for subject in subjects if isinstance(subject,dict)]
                    if len(names) == len(subjects) and all(names) and len(set(names)) == len(names):
                        sections['subjects'] = {
                            subject['name']:{**subject, 'teachers':sorted({
                                teacher['name'] for teacher in subject.get('teachers',[]) if teacher.get('name')
                            })} for subject in subjects
                        }
                walk(normalize_schedules(left),normalize_schedules(right),'details.sections')
    old, new = previous.get('freeContentSnapshot'), current.get('freeContentSnapshot')
    if isinstance(old,dict) and isinstance(new,dict) and old.get('status') in ('ok','stale') and new.get('status')=='ok' and isinstance(old.get('items'),list) and isinstance(new.get('items'),list):
        walk(ordered_records(old['items']),ordered_records(new['items']),'freeContent')
    return changes


def test_series_changes(previous, current):
    if not previous or current['status'] != 'ok':
        return []
    prior = {item.get('key', item['sourceUrl']):item for item in previous['items']}
    new_fields = previous.get('formatVersion') != current.get('formatVersion')
    alerts = []
    for item in current['items']:
        key = item.get('key', item['sourceUrl'])
        existing = prior.get(key)
        if item.get('key') and existing is None and (new_fields or not previous.get('includesPasses')):
            continue
        candidate = {key:value for key,value in item.items() if key in existing} if new_fields and existing else item
        changes = batch_changes(existing, candidate) if existing else []
        if existing is None or changes:
            alerts.append({'key':key, 'name':item['name'], 'sourceUrl':item['sourceUrl'],
                           'kind':'changed' if existing else 'new', 'changes':changes})
    previous_pages = previous.get('pageDetails', {})
    current_pages = current.get('pageDetails', {})
    for url in sorted(previous_pages.keys() & current_pages.keys()):
        old, new = previous_pages[url], current_pages[url]
        if new.get('stale'):
            continue
        changes = batch_changes({k:v for k,v in old.items() if k != 'stale'}, new)
        if changes:
            item = next((item for item in current['items'] if item['sourceUrl'] == url), None)
            if item and item.get('kind') == 'pass':
                label = ' '.join(filter(None, (item.get('exam'),item.get('audience'),'Test Pass details')))
            elif item:
                label = item['name']
            else:
                owner = next((item for item in current['items'] if item.get('overviewUrl') == url),{})
                label = f"{owner.get('exam') or 'PW'} Test Series overview"
            alerts.append({'key':url+'#details','name':label,'sourceUrl':url,'kind':'changed','changes':changes})
    return alerts


def validate_connection_target(user, host):
    project = configured_project()
    direct = host == 'db.' + project + '.supabase.co' and user == 'sst_connect_runtime'
    pooled = bool(re.fullmatch(r'[a-z0-9-]+(?:\.[a-z0-9-]+)*\.pooler\.supabase\.com', host)) and user == 'sst_connect_runtime.' + project
    if not (direct or pooled):
        raise ValueError('Use the dedicated SST runtime connection for the confirmed project')


def connect(dsn):
    import psycopg
    from psycopg.conninfo import conninfo_to_dict
    from deployment.postgres_store import postgres_tls_options
    config = conninfo_to_dict(dsn)
    validate_connection_target(config.get('user', ''), config.get('host', ''))
    db = psycopg.connect(dsn, autocommit=True, connect_timeout=15, prepare_threshold=None, **postgres_tls_options())
    return db


class CatalogStore:
    def __init__(self, db):
        self.db = db

    def daily_refresh_complete(self, day_start, day_end):
        with self.db.transaction():
            self.db.execute('SET LOCAL ROLE sst_connect_backend')
            return self.db.execute("""SELECT EXISTS (
                SELECT 1 FROM sst_connect.catalog_sync_runs
                WHERE status='success' AND started_at >= %s AND finished_at < %s
                  AND coalesce(summary->>'testSeriesStatus', summary->'testSeriesSnapshot'->>'status') = 'ok'
            )""", (day_start, day_end)).fetchone()[0]

    def start(self, run_id):
        with self.db.transaction():
            self.db.execute('SET LOCAL ROLE sst_connect_backend')
            self.db.execute("INSERT INTO sst_connect.catalog_sync_runs(id,status) VALUES(%s,'running')", (run_id,))

    def fail(self, run_id, error_code):
        with self.db.transaction():
            self.db.execute('SET LOCAL ROLE sst_connect_backend')
            self.db.execute("UPDATE sst_connect.catalog_sync_runs SET status='failed',finished_at=now(),error_code=%s WHERE id=%s AND status='running'", (error_code, run_id))

    def publish_test_series(self, run_id, snapshot):
        from psycopg.types.json import Jsonb
        with self.db.transaction():
            self.db.execute('SET LOCAL ROLE sst_connect_backend')
            self.db.execute('SELECT pg_advisory_xact_lock(746383430)')
            row = self.db.execute("""SELECT t.run_id,t.observed_at,t.format_version,t.includes_passes
                FROM sst_connect.test_series_runs t JOIN sst_connect.catalog_sync_runs r ON r.id=t.run_id
                WHERE r.status='success' AND t.status='ok' ORDER BY t.observed_at DESC LIMIT 1""").fetchone()
            previous = None
            if row:
                items = self.db.execute('SELECT payload FROM sst_connect.test_series_items WHERE run_id=%s ORDER BY position', (row[0],)).fetchall()
                pages = self.db.execute('SELECT source_url,payload FROM sst_connect.test_series_pages WHERE run_id=%s', (row[0],)).fetchall()
                previous = {'observedAt':row[1].isoformat(), 'formatVersion':row[2], 'includesPasses':row[3],
                            'items':[record[0] for record in items], 'pageDetails':dict(pages)}
            if previous and snapshot['status'] == 'ok' and snapshot.get('detailFailures'):
                prior_pages = previous.get('pageDetails', {})
                recovered = {url:{**prior_pages[url], 'stale':True}
                             for url in snapshot['detailFailures'] if url in prior_pages}
                snapshot = {**snapshot,'pageDetails':{**recovered,**snapshot.get('pageDetails', {})}}
            self.db.execute("""INSERT INTO sst_connect.test_series_runs
                (run_id,status,observed_at,baseline_at,format_version,includes_passes,detail_failures,alerts)
                VALUES(%s,%s,%s,%s,%s,%s,%s,%s)""",
                (run_id,snapshot['status'],snapshot.get('observedAt'),previous['observedAt'] if previous else None,
                 snapshot.get('formatVersion'),snapshot.get('includesPasses',False),Jsonb(snapshot.get('detailFailures',[])),
                 Jsonb(test_series_changes(previous,snapshot))))
            with self.db.cursor() as cursor:
                cursor.executemany('INSERT INTO sst_connect.test_series_items(run_id,position,payload) VALUES(%s,%s,%s)',
                    [(run_id,idx,Jsonb(item)) for idx,item in enumerate(snapshot.get('items',[]))])
                cursor.executemany('INSERT INTO sst_connect.test_series_pages(run_id,source_url,payload) VALUES(%s,%s,%s)',
                    [(run_id,url,Jsonb(page)) for url,page in snapshot.get('pageDetails',{}).items()])

    def publish(self, run_id, batches, summary):
        from psycopg.types.json import Jsonb
        with self.db.transaction():
            self.db.execute('SET LOCAL ROLE sst_connect_backend')
            self.db.execute("SET LOCAL statement_timeout='120s'")
            self.db.execute("SET LOCAL lock_timeout='5s'")
            self.db.execute('SELECT pg_advisory_xact_lock(746383430)')
            previous = self.db.execute("SELECT summary,finished_at,id FROM sst_connect.catalog_sync_runs WHERE status='success' ORDER BY finished_at DESC LIMIT 1").fetchone()
            check_baseline(summary, previous[0] if previous else None)
            changes = {'added': 0, 'changed': 0, 'unchanged': 0}
            old = {row[0]:(row[1],row[2],row[3]) for row in self.db.execute(
                'SELECT batch_id,content_hash,payload,last_seen_run FROM sst_connect.catalog_batches').fetchall()}
            rows = []
            alerts = []
            stale_plans = 0
            stale_details = 0
            stale_free_content = 0
            for bid, payload in batches.items():
                previous_payload = old.get(bid, (None, {}))[1]
                payload, stale = preserve_failed_plan(payload, previous_payload)
                stale_plans += int(stale)
                payload, stale = preserve_failed_snapshot(payload, previous_payload, 'detailSnapshot', 'data', dict)
                stale_details += int(stale)
                payload, stale = preserve_failed_snapshot(payload, previous_payload, 'freeContentSnapshot', 'items', list)
                stale_free_content += int(stale)
                if previous and bid not in old:
                    alerts.append((run_id,bid,payload['name'],'new',Jsonb([])))
                elif previous and old[bid][2] == previous[2]:
                    differences = batch_changes(previous_payload, payload)
                    if differences:
                        alerts.append((run_id,bid,payload['name'],'changed',Jsonb(differences)))
                digest = payload_hash(payload)
                changes['added' if bid not in old else 'unchanged' if old[bid][0] == digest else 'changed'] += 1
                rows.append((bid, payload['name'], Jsonb(payload), digest, payload['sourceObservedAt'], run_id))
            with self.db.cursor() as cursor:
                upsert = '''INSERT INTO sst_connect.catalog_batches
                    (batch_id,name,payload,content_hash,source_observed_at,last_seen_run)
                    VALUES(%s,%s,%s,%s,%s,%s)
                    ON CONFLICT(batch_id) DO UPDATE SET name=excluded.name,payload=excluded.payload,
                    content_hash=excluded.content_hash,source_observed_at=excluded.source_observed_at,
                    last_seen_run=excluded.last_seen_run,last_seen_at=now(),
                    changed_at=CASE WHEN catalog_batches.content_hash<>excluded.content_hash THEN now() ELSE catalog_batches.changed_at END'''
                # Keep publication atomic while bounding each driver batch.
                for start in range(0,len(rows),200):
                    cursor.executemany(upsert,rows[start:start+200])
                for start in range(0,len(alerts),200):
                    cursor.executemany('''INSERT INTO sst_connect.catalog_change_alerts
                        (run_id,batch_id,batch_name,kind,changes) VALUES(%s,%s,%s,%s,%s)
                        ON CONFLICT (run_id,batch_id) DO NOTHING''', alerts[start:start+200])
            summary = {**summary, **changes, 'planSnapshotsStale': stale_plans,
                       'detailSnapshotsStale': stale_details, 'freeContentSnapshotsStale': stale_free_content,
                       'alerts':len(alerts), 'notSeenThisRunPreserved': len(set(old) - set(batches)),
                       'batchBaselineAt':previous[1].isoformat() if previous else None}
            self.db.execute("""UPDATE sst_connect.catalog_sync_runs
                SET status='success',finished_at=now(),summary=coalesce(summary, '{}'::jsonb) || %s
                WHERE id=%s AND status='running'""", (Jsonb(summary), run_id))
        return summary
