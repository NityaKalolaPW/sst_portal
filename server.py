"""Loopback-only read-only preview. Explicit routes; local/ is never a static directory."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import argparse
import json
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
STATIC = {'/': ('index.html', 'text/html'), '/app.js': ('app.js', 'text/javascript'), '/search.mjs': ('search.mjs', 'text/javascript'), '/style.css': ('style.css', 'text/css')}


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

    def reply(self, code, payload, content_type='text/plain', head=False):
        self.send_response(code)
        for key, value in {'Content-Type': content_type + '; charset=utf-8', 'Content-Length': str(len(payload)),
                           'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
                           'Referrer-Policy': 'no-referrer', 'Cross-Origin-Resource-Policy': 'same-origin',
                           'X-Frame-Options': 'DENY',
                           'Content-Security-Policy': "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"}.items():
            self.send_header(key, value)
        self.end_headers()
        if not head:
            self.wfile.write(payload)

    def allowed_host(self):
        return self.headers.get('Host', '') == f'127.0.0.1:{self.server.server_port}'

    def do_GET(self, head=False):
        if not self.allowed_host():
            return self.reply(403, b'Loopback Host required', head=head)
        path = urlsplit(self.path).path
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
        self.reply(405, b'Read-only preview')

    do_PUT = do_PATCH = do_DELETE = do_POST


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8765)
    args = parser.parse_args()
    server = ThreadingHTTPServer(('127.0.0.1', args.port), Handler)
    print(f'SST Connect local preview: http://127.0.0.1:{server.server_port}', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == '__main__':
    main()
