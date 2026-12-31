"""Supabase Postgres storage for the existing issue API. No DDL on startup."""
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import os
import secrets
import re

from src.announcements import AccessError, digest
from src.directory import public_directory, safe_url

BATCH_FILTERS = {
    'exam':("payload->'exam'","payload->'primaryExam'"), 'class':("payload->'class'",),
    'board':("payload->'board'",), 'language':("payload->'language'",),
    'mode':("payload->'mode'",), 'status':("payload->'status'",), 'category':("payload->'catalogCategories'",),
}


def catalog_search_phrase(value):
    return ' '.join(re.findall(r'[^\W_]+', value.lower()))


def postgres_tls_options():
    """The Supabase pooler uses its vendor CA rather than a public system CA."""
    override = os.environ.get('PGSSLROOTCERT', '').strip()
    ca = Path(override).expanduser() if override else Path(__file__).resolve().parent / 'certs' / 'prod-ca-2021.crt'
    if not ca.is_file():
        raise RuntimeError('Database CA file is missing. Check PGSSLROOTCERT or the bundled Supabase CA.')
    return {'sslmode': 'verify-full', 'sslrootcert': str(ca.resolve())}


class PostgresStore:
    def __init__(self, dsn, pool=None, google_admin_emails=()):
        if pool is None:
            from psycopg.rows import dict_row
            from psycopg_pool import ConnectionPool
            pool = ConnectionPool(dsn, min_size=0, max_size=4, timeout=10, open=False,
                                  kwargs={'row_factory': dict_row, 'prepare_threshold': None,
                                          **postgres_tls_options()})
            pool.open(wait=False)
        self.pool = pool
        self.google_admin_emails = list(google_admin_emails)

    @contextmanager
    def connection(self):
        with self.pool.connection() as db:
            with db.transaction():
                db.execute('SET LOCAL ROLE sst_connect_backend')
                yield db

    def user(self, token):
        if not isinstance(token, str) or not 20 <= len(token) <= 200:
            return None
        with self.connection() as db:
            return db.execute('''SELECT u.id,u.name,
                CASE WHEN g.google_sub IS NULL THEN u.role
                     WHEN g.email=ANY(%s::text[]) THEN 'admin' ELSE 'agent' END AS role
                FROM sst_connect.sessions s
                JOIN sst_connect.users u ON u.id=s.user_id
                LEFT JOIN sst_connect.google_identities g ON g.user_id=u.id
                WHERE s.token_hash=%s AND s.expires_at>now() AND u.active
                  AND g.google_sub IS NOT NULL
                  AND lower(trim(g.email)) ~ '^[^[:space:]@]+@pw[.]live$' ''',
                (self.google_admin_emails, digest(token))).fetchone()

    def start_google_login(self, previous=None):
        binding, nonce = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        with self.connection() as db:
            db.execute('SELECT pg_advisory_xact_lock(746383421)')
            db.execute('DELETE FROM sst_connect.google_login_flows WHERE expires_at<=now()')
            if isinstance(previous, str) and 20 <= len(previous) <= 200:
                db.execute('DELETE FROM sst_connect.google_login_flows WHERE binding_hash=%s', (digest(previous),))
            if db.execute('SELECT count(*) AS count FROM sst_connect.google_login_flows').fetchone()['count'] >= 1000:
                raise AccessError('Sign-in is busy. Please try again shortly.')
            db.execute("INSERT INTO sst_connect.google_login_flows VALUES(%s,%s,now()+interval '10 minutes')", (digest(binding), digest(nonce)))
        return binding, nonce

    def google_login(self, binding, identity):
        if not isinstance(binding, str) or not 20 <= len(binding) <= 200:
            raise AccessError('Sign-in expired. Please try again.')
        session = secrets.token_urlsafe(32)
        with self.connection() as db:
            flow = db.execute('''DELETE FROM sst_connect.google_login_flows
                WHERE binding_hash=%s AND nonce_hash=%s AND expires_at>now() RETURNING binding_hash''',
                (digest(binding), digest(identity['nonce']))).fetchone()
            if not flow:
                raise AccessError('Sign-in expired or already used. Please try again.')
            # Serialize identity creation across concurrent tabs and worker processes.
            db.execute('SELECT pg_advisory_xact_lock(746383422)')
            known = db.execute('''SELECT g.user_id,u.active FROM sst_connect.google_identities g
                JOIN sst_connect.users u ON u.id=g.user_id WHERE g.google_sub=%s FOR UPDATE OF u''',
                (identity['subject'],)).fetchone()
            if known:
                if not known['active']:
                    raise AccessError('Your workspace access is disabled. Contact your administrator.')
                user_id = known['user_id']
                # A changed/reassigned email never silently joins a different Google subject.
                collision = db.execute('SELECT google_sub FROM sst_connect.google_identities WHERE email=%s AND google_sub<>%s',
                                       (identity['email'], identity['subject'])).fetchone()
                if collision:
                    raise AccessError('This account needs administrator review before signing in.')
                db.execute('UPDATE sst_connect.google_identities SET email=%s WHERE google_sub=%s', (identity['email'], identity['subject']))
                db.execute('UPDATE sst_connect.users SET name=%s,role=%s WHERE id=%s', (identity['name'], identity['role'], user_id))
            else:
                if db.execute('SELECT google_sub FROM sst_connect.google_identities WHERE email=%s', (identity['email'],)).fetchone():
                    raise AccessError('This account needs administrator review before signing in.')
                user_id = db.execute('INSERT INTO sst_connect.users(name,role) VALUES(%s,%s) RETURNING id',
                                     (identity['name'], identity['role'])).fetchone()['id']
                db.execute('INSERT INTO sst_connect.google_identities(google_sub,user_id,email) VALUES(%s,%s,%s)',
                           (identity['subject'], user_id, identity['email']))
            db.execute("INSERT INTO sst_connect.sessions VALUES(%s,%s,now()+interval '12 hours')", (digest(session), user_id))
        return session

    def discard_google_login(self, binding):
        if not isinstance(binding, str) or not 20 <= len(binding) <= 200:
            return
        with self.connection() as db:
            db.execute('DELETE FROM sst_connect.google_login_flows WHERE binding_hash=%s', (digest(binding),))

    @staticmethod
    def audit(db, event, actor_id=None, subject_id=None):
        db.execute('INSERT INTO sst_connect.audit_events(event,actor_id,subject_id) VALUES(%s,%s,%s)',
                   (event,actor_id,subject_id))

    def audit_google_denied(self):
        with self.connection() as db:
            self.audit(db,'google_login_denied')

    def cleanup_expired(self):
        """Delete expired credentials under the dedicated SST maintenance role."""
        with self.connection() as db:
            return {
                'sessions':db.execute('DELETE FROM sst_connect.sessions WHERE expires_at<=now()').rowcount,
                'googleFlows':db.execute('DELETE FROM sst_connect.google_login_flows WHERE expires_at<=now()').rowcount,
                'invites':db.execute('DELETE FROM sst_connect.invites WHERE expires_at<=now()').rowcount,
            }

    def logout(self, token):
        if token:
            with self.connection() as db:
                db.execute('DELETE FROM sst_connect.sessions WHERE token_hash=%s', (digest(token),))

    def users(self):
        with self.connection() as db:
            return db.execute('''SELECT u.id,u.name,u.active,g.email,
                CASE WHEN g.google_sub IS NULL THEN u.role
                     WHEN g.email=ANY(%s::text[]) THEN 'admin' ELSE 'agent' END AS role
                FROM sst_connect.users u LEFT JOIN sst_connect.google_identities g ON g.user_id=u.id ORDER BY u.id''',
                (self.google_admin_emails,)).fetchall()

    def set_active(self, actor, user_id, active):
        if actor['role'] != 'admin':
            raise AccessError('Administrator access required')
        if type(user_id) is not int or type(active) is not bool:
            raise ValueError('Invalid access change')
        with self.connection() as db:
            target = db.execute('''SELECT u.active,CASE WHEN g.google_sub IS NULL THEN u.role
                WHEN g.email=ANY(%s::text[]) THEN 'admin' ELSE 'agent' END AS role
                FROM sst_connect.users u LEFT JOIN sst_connect.google_identities g ON g.user_id=u.id
                WHERE u.id=%s FOR UPDATE OF u''', (self.google_admin_emails, user_id)).fetchone()
            if not target or target['role'] != 'agent':
                raise ValueError('Only agent access can be changed here')
            if target['active'] == active:
                return
            db.execute('UPDATE sst_connect.users SET active=%s WHERE id=%s', (active, user_id))
            if not active:
                db.execute('DELETE FROM sst_connect.sessions WHERE user_id=%s', (user_id,))
                db.execute('DELETE FROM sst_connect.invites WHERE user_id=%s', (user_id,))
            self.audit(db,'user_restored' if active else 'user_deactivated',actor['id'],user_id)

    def publish(self, token, title, body, source_url, request_key):
        user = self.user(token)
        if not user or user['role'] != 'admin':
            raise AccessError('Only an administrator can publish issues')
        if not isinstance(title, str) or not 1 <= len(title.strip()) <= 160:
            raise ValueError('Enter an issue title (1–160 characters)')
        if not isinstance(body, str) or not 1 <= len(body.strip()) <= 10000:
            raise ValueError('Enter issue details (1–10,000 characters)')
        if source_url is not None and (not isinstance(source_url, str) or len(source_url) > 2048 or not safe_url(source_url)):
            raise ValueError('Source link must be a valid HTTPS URL')
        if not isinstance(request_key, str) or not 16 <= len(request_key) <= 100:
            raise ValueError('Publication identifier is missing')
        title, body, source_url = title.strip(), body.strip(), source_url.strip() if source_url else None
        with self.connection() as db:
            inserted = db.execute('''INSERT INTO sst_connect.issues(title,body,source_url,author_id,request_key)
                VALUES(%s,%s,%s,%s,%s) ON CONFLICT(author_id,request_key) DO NOTHING RETURNING id''',
                       (title, body, source_url, user['id'], request_key)).fetchone()
            if inserted:
                self.audit(db,'issue_published',user['id'],inserted['id'])
                return inserted['id']
            row = db.execute('SELECT id,title,body,source_url FROM sst_connect.issues WHERE author_id=%s AND request_key=%s',
                             (user['id'], request_key)).fetchone()
            if (row['title'], row['body'], row['source_url']) != (title, body, source_url):
                raise ValueError('Publication identifier was already used for different content')
            return row['id']

    def feed(self, token, before=None, query='', unread_only=False):
        user = self.user(token)
        if not user:
            raise AccessError('Sign in to view issues')
        if before is not None and (type(before) is not int or not 0 < before < 2**63):
            raise ValueError('Invalid page cursor')
        if not isinstance(query, str) or len(query) > 200:
            raise ValueError('Search must be at most 200 characters')
        conditions, parameters = ['TRUE'], [user['id'], user['id'], user['id']]
        if before is not None:
            conditions.append('i.id<%s'); parameters.append(before)
        if unread_only:
            conditions.append('r.issue_id IS NULL AND (i.author_id IS NULL OR i.author_id<>%s)'); parameters.append(user['id'])
        for term in query.lower().split():
            conditions.append("strpos(lower(i.title || chr(10) || i.body || chr(10) || coalesce(i.author_label,u.name)),%s)>0")
            parameters.append(term)
        with self.connection() as db:
            rows = db.execute('''SELECT i.id,i.title,i.body,i.source_url AS "sourceUrl",i.published_at AS "publishedAt",
                coalesce(i.author_label,u.name) AS "authorName",coalesce(i.author_id=%s,false) AS "isOwn",
                (r.issue_id IS NOT NULL OR coalesce(i.author_id=%s,false)) AS "isRead"
                FROM sst_connect.issues i LEFT JOIN sst_connect.users u ON u.id=i.author_id
                LEFT JOIN sst_connect.issue_reads r ON r.issue_id=i.id AND r.user_id=%s WHERE ''' +
                ' AND '.join(conditions) + ' ORDER BY i.id DESC LIMIT 51', parameters).fetchall()
            unread = db.execute('''SELECT count(*) AS count FROM sst_connect.issues i WHERE
                (i.author_id IS NULL OR i.author_id<>%s) AND NOT EXISTS
                (SELECT 1 FROM sst_connect.issue_reads r WHERE r.issue_id=i.id AND r.user_id=%s)''', (user['id'], user['id'])).fetchone()['count']
        items = [{**row, 'publishedAt': row['publishedAt'].isoformat()} for row in rows[:50]]
        return {'items': items, 'unreadCount': unread, 'nextBefore': items[-1]['id'] if len(rows)>50 else None}

    def mark_read(self, token, issue_id):
        user = self.user(token)
        if not user:
            raise AccessError('Sign in to mark an issue as read')
        if type(issue_id) is not int or not 0 < issue_id < 2**63:
            raise ValueError('Invalid issue identifier')
        with self.connection() as db:
            if not db.execute('SELECT id FROM sst_connect.issues WHERE id=%s', (issue_id,)).fetchone():
                raise ValueError('Issue was not found')
            db.execute('INSERT INTO sst_connect.issue_reads(user_id,issue_id) VALUES(%s,%s) ON CONFLICT DO NOTHING', (user['id'], issue_id))

    def directory(self):
        with self.connection() as db:
            row = db.execute('SELECT payload FROM sst_connect.directory WHERE id=1').fetchone()
            return public_directory(row['payload'] if row else None)

    def catalog_batches(self, query='', offset=0, limit=50, *, filters=None):
        if not isinstance(query, str) or len(query) > 120:
            raise ValueError('Batch search is too long')
        if type(offset) is not int or not 0 <= offset <= 1000000:
            raise ValueError('Invalid batch page')
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError('Invalid batch page size')
        phrase = catalog_search_phrase(query)
        where = 'last_seen_run=%s'
        params = []
        if phrase:
            where += " AND search_document @@ phraseto_tsquery('simple',%s)"
            params.append(phrase)
        elif query.strip():
            where += ' AND FALSE'
        for key,value in (filters or {}).items():
            if key not in BATCH_FILTERS or not isinstance(value,str) or not 0 < len(value.strip()) <= 120:
                raise ValueError('Unsupported catalog filter')
            value = value.strip().lower()
            if key == 'class':
                value = re.sub(r'^class\s+', '', value)
            clauses = []
            for field in BATCH_FILTERS[key]:
                array = f"CASE WHEN jsonb_typeof({field})='array' THEN {field} ELSE jsonb_build_array({field}) END"
                clause = "lower(trim(filter.value))"
                if key == 'class':
                    clause = f"regexp_replace({clause},'^class[[:space:]]+','')"
                clauses.append(f"EXISTS (SELECT 1 FROM jsonb_array_elements_text({array}) AS filter(value) WHERE {clause}=%s)")
                params.append(value)
            where += ' AND (' + ' OR '.join(clauses) + ')'
        with self.connection() as db:
            observed = db.execute("""SELECT id FROM sst_connect.catalog_sync_runs WHERE status='success'
                ORDER BY finished_at DESC LIMIT 1""").fetchone()
            if not observed:
                latest = db.execute('SELECT status FROM sst_connect.catalog_sync_runs ORDER BY started_at DESC LIMIT 1').fetchone()
                state = 'unavailable' if latest and latest['status']=='failed' else 'loading' if latest else 'not_imported'
                return {'items':[],'total':0,'offset':offset,'limit':limit,'hasSnapshot':False,'state':state}
            params.insert(0,observed['id'])
            total=db.execute(f'SELECT count(*) AS count FROM sst_connect.catalog_batches WHERE {where}',params).fetchone()['count']
            rows=db.execute(f'''SELECT batch_id AS "batchId",name,payload->>'status' AS status,payload->'exam' AS exam,
                payload->>'primaryExam' AS "primaryExam",payload->>'class' AS class,
                payload->>'language' AS language,payload->>'mode' AS mode,
                payload->'fee' AS fee,payload->>'startDate' AS "startDate",
                payload->>'endDate' AS "endDate",payload->>'registrationEndDate' AS "registrationEndDate",
                payload->'isTestingBatch' AS "isTestingBatch",payload->>'batchCode' AS "batchCode",
                payload->>'type' AS type,payload->'catalogCategories' AS categories,
                payload->>'sourceUrl' AS "sourceUrl",payload->>'sourceObservedAt' AS "sourceObservedAt"
                FROM sst_connect.catalog_batches WHERE {where} ORDER BY lower(name),batch_id LIMIT %s OFFSET %s''',
                [*params,limit,offset]).fetchall()
        return {'items':rows,'total':total,'offset':offset,'limit':limit,'hasSnapshot':True}

    def catalog_test_series(self, query=''):
        if not isinstance(query, str) or len(query) > 120:
            raise ValueError('Test series search is too long')
        with self.connection() as db:
            row = db.execute("""SELECT t.run_id,t.observed_at,
                t.run_id<>(SELECT id FROM sst_connect.catalog_sync_runs ORDER BY started_at DESC LIMIT 1) AS stale
                FROM sst_connect.test_series_runs t JOIN sst_connect.catalog_sync_runs r ON r.id=t.run_id
                WHERE t.status='ok' AND r.status='success' ORDER BY t.observed_at DESC LIMIT 1""").fetchone()
            if not row:
                attempt = db.execute('SELECT EXISTS(SELECT 1 FROM sst_connect.test_series_runs) AS present').fetchone()
                return {'items':[],'observedAt':None,'state':'unavailable' if attempt['present'] else 'not_imported'}
            items = [item['payload'] for item in db.execute('''SELECT payload FROM sst_connect.test_series_items
                WHERE run_id=%s ORDER BY position''', (row['run_id'],)).fetchall()]
            phrase = catalog_search_phrase(query)
            if query.strip():
                items = [item for item in items if phrase and any(
                    f' {phrase} ' in f' {catalog_search_phrase(field)} '
                    for field in [item['name'], *item['categories'],
                                  ' '.join(filter(None, (item.get('exam'),item.get('audience')))),
                                  ' '.join(filter(None, (item.get('audience'),item.get('exam')))),
                                  item.get('audience') or '']
                )]
            urls = {item.get(field) for item in items for field in ('sourceUrl','overviewUrl')} - {None}
            details = {page['source_url']:page['payload'] for page in db.execute('''SELECT source_url,payload
                FROM sst_connect.test_series_pages WHERE run_id=%s AND source_url=ANY(%s)''',
                (row['run_id'],list(urls))).fetchall()} if urls else {}
        return {'items':items,'pageDetails':details,'observedAt':row['observed_at'].isoformat(),'stale':row['stale']}

    def catalog_batch_detail(self, batch_id):
        if not isinstance(batch_id, str) or not re.fullmatch(r'[0-9a-f]{24}', batch_id):
            raise ValueError('Invalid batch ID')
        with self.connection() as db:
            return db.execute('''SELECT batch_id AS "batchId",name,payload->'isTestingBatch' AS "isTestingBatch",
                payload->>'batchCode' AS "batchCode",payload->>'type' AS type,payload->>'status' AS status,
                payload->'planSnapshot' AS "planSnapshot", payload->'detailSnapshot' AS "detailSnapshot", payload->'freeContentSnapshot' AS "freeContentSnapshot", payload->>'description' AS description,
                payload->>'shortDescription' AS "shortDescription", payload->>'sourceUrl' AS "sourceUrl",
                payload->>'sourceObservedAt' AS "sourceObservedAt", changed_at AS "changedAt"
                FROM sst_connect.catalog_batches WHERE batch_id=%s AND
                last_seen_run=(SELECT id FROM sst_connect.catalog_sync_runs WHERE status='success'
                ORDER BY finished_at DESC LIMIT 1)''', (batch_id,)).fetchone()

    def catalog_alerts(self, offset=0, limit=20):
        if type(offset) is not int or not 0 <= offset <= 1000000 or type(limit) is not int or not 1 <= limit <= 50:
            raise ValueError('Invalid alert page')
        with self.connection() as db:
            rows=db.execute('''SELECT "batchId","batchName",kind,changes,"createdAt","sourceUrl","baselineAt","catalogType"
                FROM (
                    SELECT a.batch_id AS "batchId",a.batch_name AS "batchName",a.kind,a.changes,
                           a.created_at AS "createdAt",NULL::text AS "sourceUrl",
                           r.summary->>'batchBaselineAt' AS "baselineAt",'batch' AS "catalogType",a.batch_id AS sort_key
                    FROM sst_connect.catalog_change_alerts a
                    JOIN sst_connect.catalog_sync_runs r ON r.id=a.run_id AND r.status='success'
                    UNION ALL
                    SELECT NULL, alert->>'name',alert->>'kind',alert->'changes',
                           t.observed_at,alert->>'sourceUrl',t.baseline_at::text,'testSeries',alert->>'key'
                    FROM sst_connect.test_series_runs t
                    JOIN sst_connect.catalog_sync_runs r ON r.id=t.run_id AND r.status='success'
                    CROSS JOIN LATERAL jsonb_array_elements(t.alerts) AS alerts(alert)
                    WHERE t.status='ok'
                ) AS changes_feed
                ORDER BY "createdAt" DESC,"catalogType",sort_key LIMIT %s OFFSET %s''', (limit+1,offset)).fetchall()
        items=rows[:limit]
        for row in items:
            row['createdAt']=row['createdAt'].isoformat()
        return {'items':items,'nextOffset':offset+limit if len(rows)>limit else None}

    def catalog_status(self):
        with self.connection() as db:
            latest=db.execute('''SELECT status,started_at,finished_at,error_code
                FROM sst_connect.catalog_sync_runs ORDER BY started_at DESC LIMIT 1''').fetchone()
            success=db.execute('''SELECT finished_at,summary - 'testSeriesSnapshot' AS summary FROM sst_connect.catalog_sync_runs
                WHERE status='success' ORDER BY finished_at DESC LIMIT 1''').fetchone()
            count=db.execute('''SELECT count(*) AS count FROM sst_connect.catalog_batches
                WHERE last_seen_run=(SELECT id FROM sst_connect.catalog_sync_runs
                    WHERE status='success' ORDER BY finished_at DESC LIMIT 1)''').fetchone()['count']
        def iso(value): return value.isoformat() if value else None
        return {'batchCount':count,
            'latestAttempt':({'status':latest['status'],'startedAt':iso(latest['started_at']),
                'finishedAt':iso(latest['finished_at']),'errorCode':latest['error_code']}
                if latest else None),
            'lastSuccess':({'finishedAt':iso(success['finished_at']),'summary':success['summary']}
                if success else None)}
