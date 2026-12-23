"""Synthetic identities/content only, isolated temporary SQLite databases."""
import http.client
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest

from server import Handler
from src.announcements import AnnouncementStore, AccessError, digest


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'issues.sqlite3'
        self.store = AnnouncementStore(self.path)
        self.admin = self.store.redeem(self.store.invite('Synthetic Admin', 'admin'))
        self.agent = self.store.redeem(self.store.invite('Synthetic Agent', 'agent'))
        self.other = self.store.redeem(self.store.invite('Synthetic Other', 'agent'))

    def tearDown(self):
        self.temp.cleanup()

    def publish(self, title='Synthetic issue', body='Synthetic issue details', key='synthetic-request-0001'):
        return self.store.publish(self.admin, title, body, None, key)

    def test_broadcast_reaches_other_users_and_offline_users_after_restart(self):
        issue = self.publish()
        reopened = AnnouncementStore(self.path)
        for token in (self.agent, self.other):
            result = reopened.feed(token)
            self.assertEqual(result['unreadCount'], 1)
            self.assertEqual(result['items'][0]['id'], issue)
            self.assertFalse(result['items'][0]['isRead'])
        self.assertEqual(reopened.feed(self.admin)['unreadCount'], 0)

    def test_read_state_is_per_user_persistent_and_idempotent(self):
        issue = self.publish()
        self.store.mark_read(self.agent, issue)
        self.store.mark_read(self.agent, issue)
        self.assertEqual(AnnouncementStore(self.path).feed(self.agent)['unreadCount'], 0)
        self.assertEqual(self.store.feed(self.other)['unreadCount'], 1)
        self.assertTrue(self.store.feed(self.agent)['items'][0]['isRead'])
        self.assertEqual(self.store.feed(self.agent, unread_only=True)['items'], [])

    def test_unauthenticated_or_agent_cannot_publish(self):
        for token in (None, 'unrecognized-session', self.agent):
            with self.assertRaises(AccessError):
                self.store.publish(token, 'Test', 'Details', None, 'synthetic-request-0001')
        with self.assertRaises(AccessError):
            self.store.feed(None)
        with self.assertRaises(AccessError):
            self.store.mark_read(None, 1)

    def test_access_link_single_use_expiry_logout_and_session_hashes(self):
        invite = self.store.invite('Synthetic New', 'agent')
        session = self.store.redeem(invite)
        with self.assertRaises(AccessError):
            self.store.redeem(invite)
        self.store.logout(session)
        self.assertIsNone(self.store.user(session))
        with self.store.connection() as db:
            self.assertNotIn(self.admin, [r[0] for r in db.execute('SELECT token_hash FROM sessions')])
            db.execute('UPDATE sessions SET expires=? WHERE token_hash=?', (time.time() - 1, digest(self.agent)))
        self.assertIsNone(self.store.user(self.agent))
        expired = self.store.invite('Synthetic Expired', 'agent')
        with self.store.connection() as db:
            db.execute('UPDATE invites SET expires=? WHERE token_hash=?', (time.time() - 1, digest(expired)))
        with self.assertRaises(AccessError):
            self.store.redeem(expired)

    def test_reissuing_access_retains_user_and_read_history(self):
        issue = self.publish()
        self.store.mark_read(self.agent, issue)
        identity = self.store.user(self.agent)
        old_link = self.store.invite(user_id=identity['id'])
        new_link = self.store.invite(user_id=identity['id'])
        with self.assertRaises(AccessError):
            self.store.redeem(old_link)
        session = self.store.redeem(new_link)
        self.assertEqual(self.store.user(session), identity)
        self.assertEqual(self.store.feed(session)['unreadCount'], 0)

    def test_duplicate_retry_does_not_publish_twice(self):
        first = self.publish()
        self.assertEqual(self.publish(), first)
        self.assertEqual(len(self.store.feed(self.agent)['items']), 1)
        with self.assertRaisesRegex(ValueError, 'different content'):
            self.publish(body='Changed details')

    def test_title_body_source_and_request_validation(self):
        for title, body, source, key in [('', 'Body', None, 'synthetic-key-0001'),
            ('Title', '', None, 'synthetic-key-0001'), ('x' * 161, 'Body', None, 'synthetic-key-0001'),
            ('Title', 'Body', 'javascript:alert(1)', 'synthetic-key-0001'),
            ('Title', 'Body', 'https://name:password@example.com', 'synthetic-key-0001'),
            ('Title', 'Body', None, 'short')]:
            with self.assertRaises(ValueError):
                self.store.publish(self.admin, title, body, source, key)
        for invalid in (True, '1', 0, -1, 9999):
            with self.assertRaises(ValueError):
                self.store.mark_read(self.agent, invalid)

    def test_history_pagination_search_and_unread_filters(self):
        for i in range(53):
            self.publish(title=f'Synthetic issue {i}', body='Needle sample' if i == 0 else 'Other sample', key=f'synthetic-request-{i:04}')
        first = self.store.feed(self.agent)
        second = self.store.feed(self.agent, first['nextBefore'])
        self.assertEqual(len(first['items']), 50)
        self.assertEqual(len(second['items']), 3)
        self.assertIsNone(second['nextBefore'])
        self.assertFalse({r['id'] for r in first['items']} & {r['id'] for r in second['items']})
        self.assertEqual(second['unreadCount'], 53)
        hits = self.store.feed(self.agent, query='NEEDLE sample', unread_only=True)
        self.assertEqual(len(hits['items']), 1)
        self.store.mark_read(self.agent, hits['items'][0]['id'])
        self.assertFalse(self.store.feed(self.agent, query='needle', unread_only=True)['items'])


class HttpAnnouncementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.store = AnnouncementStore(Path(cls.temp.name) / 'issues.sqlite3')
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        cls.server.issue_store = cls.store
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()
        cls.temp.cleanup()

    def request(self, path, payload=None, cookie=None, headers=None):
        values = {'Origin': f'http://127.0.0.1:{self.server.server_port}', 'X-SST-Request': '1', 'Content-Type': 'application/json'}
        if cookie:
            values['Cookie'] = cookie
        if headers:
            values.update(headers)
        connection = http.client.HTTPConnection('127.0.0.1', self.server.server_port)
        connection.request('POST' if payload is not None else 'GET', path,
                           json.dumps(payload) if payload is not None else None, values)
        response = connection.getresponse()
        status, response_headers, body = response.status, dict(response.getheaders()), response.read()
        connection.close()
        return status, response_headers, json.loads(body)

    def login(self, role):
        token = self.store.invite(f'Synthetic {role}', role)
        status, headers, body = self.request('/api/access', {'token': token, 'role': 'admin'})
        self.assertEqual(status, 200)
        self.assertEqual(body['user']['role'], role)
        self.assertIn('HttpOnly', headers['Set-Cookie'])
        self.assertIn('SameSite=Strict', headers['Set-Cookie'])
        return headers['Set-Cookie'].split(';')[0]

    def test_two_user_publication_read_and_permissions(self):
        admin, agent, other = self.login('admin'), self.login('agent'), self.login('agent')
        payload = {'title': '<script>synthetic literal text</script>', 'body': 'Synthetic details', 'requestKey': 'http-synthetic-request-0001'}
        self.assertEqual(self.request('/api/issues', payload)[0], 401)
        self.assertEqual(self.request('/api/issues', {**payload, 'role': 'admin'}, agent)[0], 403)
        status, _, result = self.request('/api/issues', payload, admin)
        self.assertEqual(status, 201)
        self.assertEqual(self.request('/api/issues', payload, admin)[2]['id'], result['id'])
        for cookie in (agent, other):
            status, _, feed = self.request('/api/issues', cookie=cookie)
            self.assertEqual(status, 200)
            self.assertEqual(feed['unreadCount'], 1)
            self.assertEqual(feed['items'][0]['title'], payload['title'])
        self.assertEqual(self.request('/api/issues/read', {'issueId': result['id']}, agent)[0], 200)
        self.assertEqual(self.request('/api/issues', cookie=agent)[2]['unreadCount'], 0)
        self.assertEqual(self.request('/api/issues', cookie=other)[2]['unreadCount'], 1)
        self.assertEqual(self.request('/api/logout', {}, agent)[0], 200)
        self.assertEqual(self.request('/api/issues', cookie=agent)[0], 401)

    def test_host_origin_custom_header_and_body_validation(self):
        token = self.store.invite('Synthetic CSRF test', 'agent')
        self.assertEqual(self.request('/api/access', {'token': token}, headers={'Origin': 'https://untrusted.example'})[0], 403)
        self.assertEqual(self.request('/api/access', {'token': token}, headers={'X-SST-Request': ''})[0], 403)
        self.assertEqual(self.request('/api/access', {'token': token}, headers={'Host': 'untrusted.example'})[0], 403)
        self.assertEqual(self.request('/api/access', {'token': token}, headers={'Content-Type': 'text/plain'})[0], 415)
        self.assertEqual(self.request('/api/access', {'token': token, 'padding': 'x' * 66000})[0], 413)
        self.assertEqual(self.request('/api/access', {'token': token})[0], 200)
        self.assertEqual(self.request('/api/issues?before=not-a-number')[0], 400)

    def test_admin_can_provision_agent_without_role_escalation(self):
        admin, agent = self.login('admin'), self.login('agent')
        self.assertEqual(self.request('/api/users', cookie=agent)[0], 403)
        self.assertEqual(self.request('/api/users/access', {'name': 'Denied'}, agent)[0], 403)
        status, _, result = self.request('/api/users/access', {'name': 'Synthetic new agent', 'role': 'admin'}, admin)
        self.assertEqual(status, 201)
        invite = result['accessUrl'].split('#access=')[1]
        self.assertEqual(self.request('/api/access', {'token': invite})[2]['user']['role'], 'agent')
        status, _, result = self.request('/api/users', cookie=admin)
        self.assertEqual(status, 200)
        admin_id = next(user['id'] for user in result['users'] if user['role'] == 'admin')
        self.assertEqual(self.request('/api/users/access', {'userId': admin_id}, admin)[0], 400)


if __name__ == '__main__':
    unittest.main()
