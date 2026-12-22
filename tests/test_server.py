from contextlib import contextmanager
import http.client
from http.server import ThreadingHTTPServer
import json
import threading
import unittest
from unittest.mock import patch

from server import Handler


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def request(self, path, method='GET', headers=None):
        connection = http.client.HTTPConnection('127.0.0.1', self.server.server_port)
        connection.request(method, path, headers=headers or {})
        response = connection.getresponse()
        result = response.status, dict(response.getheaders()), response.read()
        connection.close()
        return result

    def test_static_and_security_headers(self):
        for path in ['/', '/app.js', '/announcements.js', '/search.mjs', '/style.css']:
            status, headers, _ = self.request(path)
            self.assertEqual(status, 200)
            self.assertEqual(headers['Cache-Control'], 'no-store')
            self.assertIn("default-src 'self'", headers['Content-Security-Policy'])
            self.assertNotIn('Access-Control-Allow-Origin', headers)

    def test_private_routes_and_traversal_not_served(self):
        for path in ['/local/directory.json', '/local/review.json', '/local/source-snapshots.json', '/local/announcements.sqlite3', '/local/admin-access.txt', '/.git/config', '/../server.py', '/%2e%2e/server.py']:
            self.assertEqual(self.request(path)[0], 404)

    def test_write_methods_and_dns_rebinding_host_rejected(self):
        for method in ['POST', 'PUT', 'PATCH', 'DELETE']:
            self.assertEqual(self.request('/api/directory', method)[0], 405)
        self.assertEqual(self.request('/api/directory', headers={'Host': 'untrusted.example'})[0], 403)

    def test_api_honest_empty_and_failure_states(self):
        with patch('server.read_directory', return_value={'state': 'not_imported', 'forms': [], 'escalations': []}):
            status, _, body = self.request('/api/directory')
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body)['state'], 'not_imported')
        with patch('server.read_directory', side_effect=ValueError('bad JSON')):
            status, _, body = self.request('/api/directory')
            self.assertEqual(status, 503)
            self.assertEqual(json.loads(body)['state'], 'unavailable')


if __name__ == '__main__':
    unittest.main()
