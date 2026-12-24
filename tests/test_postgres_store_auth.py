from contextlib import contextmanager
import unittest

from deployment.postgres_store import PostgresStore


class FakeConnection:
    def __init__(self):
        self.user_query = None

    @contextmanager
    def transaction(self):
        yield self

    def execute(self, query, params=None):
        if 'SELECT u.id,u.name' in query:
            self.user_query = query
        return self

    def fetchone(self):
        return None


class FakePool:
    def __init__(self, connection):
        self.db = connection

    @contextmanager
    def connection(self):
        yield self.db


class PostgresSessionDomainTests(unittest.TestCase):
    def test_protected_google_sessions_require_exact_pw_live_identity(self):
        db = FakeConnection()
        store = PostgresStore('unused-synthetic-dsn', pool=FakePool(db))
        self.assertIsNone(store.user('synthetic-session-token'))
        self.assertIn("lower(trim(g.email)) ~ '^[^[:space:]@]+@pw[.]live$'", db.user_query)
        self.assertIn('g.google_sub IS NOT NULL', db.user_query)


if __name__ == '__main__':
    unittest.main()
