"""Loopback preview with read-only source directory and authenticated issue notices."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import argparse
import json
from http.cookies import SimpleCookie, CookieError
from pathlib import Path
import sqlite3
from urllib.parse import urlsplit, parse_qs
from src.announcements import AnnouncementStore, AccessError

ROOT = Path(__file__).resolve().parent
STATIC = {'/': ('index.html', 'text/html'), '/app.js': ('app.js', 'text/javascript'), '/announcements.js': ('announcements.js', 'text/javascript'), '/users.js': ('users.js', 'text/javascript'), '/search.mjs': ('search.mjs', 'text/javascript'), '/batch-date.mjs': ('batch-date.mjs', 'text/javascript'), '/batch-display.mjs': ('batch-display.mjs', 'text/javascript'), '/style.css': ('style.css', 'text/css'), '/sst-connect-logo.png': ('sst-connect-logo.png', 'image/png')}


def read_directory(path):
    if not path.exists():
        return {'schemaVersion': 1, 'observedAt': None, 'forms': [], 'escalations': [], 'state': 'not_imported'}
    data = json.loads(path.read_text(encoding='utf-8'))
    # Allow only directory fields, including inside nested source/contact objects.
    # Unexpected future fields must never become a client-visible data collection.
    clean = {'schemaVersion': 1, 'state': 'available', 'observedAt': data['observedAt']}
    source_fields = ('url', 'spreadsheetId', 'tab', 'row', 'observedAt', 'modifiedAt', 'effectiveAt')
    common_fields = ('id', 'kind', 'name', 'group', 'status')
    for kind in ('forms', 'escalations'):
        clean[kind] = []
        for record in data[kind]:
            if record.get('status') != 'source_consistent':
                continue
            r = {key: record[key] for key in common_fields if key in record}
            origin = record.get('source', {})
            r['source'] = {key: origin[key] for key in source_fields if key in origin}
            if kind == 'forms':
                for key in ('filledBy', 'purpose', 'url', 'destinationAccess'):
                    if key in record:
                        r[key] = record[key]
                tracker = record.get('tracker')
                r['tracker'] = {key: tracker[key] for key in ('title', 'url') if key in tracker} if tracker else None
            else:
                r['contacts'] = [{'role': c['role'], 'value': {key: c['value'][key] for key in ('text', 'emails') if key in c['value']} if c['value'] else None} for c in record['contacts']]
                r['notes'] = record.get('notes', [])
            clean[kind].append(r)
    return clean


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass  # Do not log queries or directory content.

    def reply(self, code, payload, content_type='text/plain', head=False, cookie=None):
        self.send_response(code)
        for key, value in {'Content-Type': content_type + '; charset=utf-8', 'Content-Length': str(len(payload)),
                           'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
                           'Referrer-Policy': 'no-referrer', 'Cross-Origin-Resource-Policy': 'same-origin',
                           'X-Frame-Options': 'DENY',
                           'Content-Security-Policy': "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"}.items():
            self.send_header(key, value)
        if cookie:
            self.send_header('Set-Cookie', cookie)
        self.end_headers()
        if not head:
            self.wfile.write(payload)

    def allowed_host(self):
        return self.headers.get('Host', '') == f'127.0.0.1:{self.server.server_port}'

    def session_token(self):
        try:
            cookies = SimpleCookie(self.headers.get('Cookie', ''))
            return cookies['sst_session'].value if 'sst_session' in cookies else None
        except CookieError:
            return None

    def json_reply(self, code, data, head=False, cookie=None):
        return self.reply(code, json.dumps(data, ensure_ascii=False).encode('utf-8'), 'application/json', head, cookie)

    def do_GET(self, head=False):
        if not self.allowed_host():
            return self.reply(403, b'Loopback Host required', head=head)
        path = urlsplit(self.path).path
        if path == '/api/auth/config':
            return self.json_reply(200, {'googleEnabled': False, 'googleClientId': None, 'domain': 'pw.live'}, head=head)
        if path in ('/api/session', '/api/issues', '/api/users'):
            try:
                store = self.server.issue_store
                token = self.session_token()
                if path == '/api/session':
                    return self.json_reply(200, {'user': store.user(token)}, head)
                if path == '/api/users':
                    current=store.user(token)
                    if not current:
                        return self.json_reply(401, {'error':'Sign in to continue'}, head)
                    if current['role']!='admin':
                        return self.json_reply(403, {'error':'Administrator access required'}, head)
                    return self.json_reply(200, {'users':store.users()}, head)
                query = parse_qs(urlsplit(self.path).query)
                cursor = query.get('before', [None])[0]
                return self.json_reply(200, store.feed(token, int(cursor) if cursor else None,
                    query.get('q', [''])[0], query.get('unread', ['0'])[0] == '1'), head)
            except AccessError as error:
                return self.json_reply(401, {'error': str(error)}, head)
            except (ValueError, OverflowError):
                return self.json_reply(400, {'error': 'Invalid page cursor'}, head)
            except (sqlite3.Error, OSError):
                return self.json_reply(503, {'error': 'Issue storage is unavailable'}, head)
        if path == '/api/directory':
            try:
                data = read_directory(ROOT / 'local/directory.json')
            except (ValueError, KeyError, TypeError, OSError):
                return self.reply(503, b'{"state":"unavailable"}', 'application/json', head)
            return self.reply(200, json.dumps(data, ensure_ascii=False).encode('utf-8'), 'application/json', head)
        if path in STATIC:
            filename, mime = STATIC[path]
            return self.reply(200, (ROOT / 'src' / filename).read_bytes(), mime, head)
        self.reply(404, b'Not found', head=head)

    def do_HEAD(self):
        self.do_GET(True)

    def do_POST(self):
        path = urlsplit(self.path).path
        if not self.allowed_host():
            return self.json_reply(403, {'error': 'Loopback Host required'})
        if path not in ('/api/access', '/api/logout', '/api/issues', '/api/issues/read', '/api/users/access'):
            return self.reply(405, b'Source directory is read-only')
        expected_origin = f'http://127.0.0.1:{self.server.server_port}'
        if self.headers.get('Origin') not in (None, expected_origin) or self.headers.get('X-SST-Request') != '1':
            return self.json_reply(403, {'error': 'Same-origin application request required'})
        if self.headers.get('Content-Type', '').split(';')[0].strip() != 'application/json':
            return self.json_reply(415, {'error': 'JSON request required'})
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= 65536:
                return self.json_reply(413, {'error': 'Request body is missing or too large'})
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict):
                raise ValueError('JSON object required')
            store = self.server.issue_store
            token = self.session_token()
            if path == '/api/access':
                session = store.redeem(payload.get('token'))
                return self.json_reply(200, {'user': store.user(session)}, cookie=f'sst_session={session}; Path=/; HttpOnly; SameSite=Strict; Max-Age=43200')
            if path == '/api/logout':
                store.logout(token)
                return self.json_reply(200, {'ok': True}, cookie='sst_session=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0')
            user = store.user(token)
            if not user:
                return self.json_reply(401, {'error': 'Sign in to continue'})
            if path=='/api/users/access':
                if user['role']!='admin':
                    return self.json_reply(403, {'error':'Administrator access required'})
                target=payload.get('userId')
                if target is not None:
                    known=next((u for u in store.users() if u['id']==target),None)
                    if type(target) is not int or not known or known['role']!='agent':
                        raise ValueError('Choose an agent account')
                    access=store.invite(user_id=target)
                else:
                    access=store.invite(payload.get('name'),'agent')
                return self.json_reply(201, {'accessUrl':expected_origin+'/#access='+access})
            if path == '/api/issues':
                if user['role'] != 'admin':
                    return self.json_reply(403, {'error': 'Only an administrator can publish issues'})
                issue = store.publish(token, payload.get('title'), payload.get('body'), payload.get('sourceUrl'), payload.get('requestKey'))
                return self.json_reply(201, {'id': issue})
            store.mark_read(token, payload.get('issueId'))
            return self.json_reply(200, {'ok': True})
        except AccessError as error:
            return self.json_reply(401, {'error': str(error)})
        except (ValueError, UnicodeDecodeError) as error:
            return self.json_reply(400, {'error': str(error) if not isinstance(error, json.JSONDecodeError) else 'Invalid JSON request'})
        except (sqlite3.Error, OSError):
            return self.json_reply(503, {'error': 'Issue storage is unavailable; retry later'})

    def reject_write(self):
        self.reply(405, b'Method not supported')

    do_PUT = do_PATCH = do_DELETE = reject_write


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8765)
    args = parser.parse_args()
    server = ThreadingHTTPServer(('127.0.0.1', args.port), Handler)
    server.issue_store = AnnouncementStore(ROOT / 'local/announcements.sqlite3')
    print(f'SST Connect local preview: http://127.0.0.1:{server.server_port}', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == '__main__':
    main()
