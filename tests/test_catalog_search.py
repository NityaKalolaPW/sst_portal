from contextlib import contextmanager
import unittest

from deployment.postgres_store import PostgresStore


class FakeConnection:
    def __init__(self):
        self.calls = []
    @contextmanager
    def transaction(self):
        yield self
    def execute(self, query, params=None):
        self.calls.append((query, params))
        return self
    def fetchone(self):
        return {'count': 0}
    def fetchall(self):
        return []


class FakePool:
    def __init__(self, db):
        self.db = db
    @contextmanager
    def connection(self):
        yield self.db


class CatalogSearchTests(unittest.TestCase):
    def test_search_splits_case_and_punctuation_and_uses_parameters(self):
        db = FakeConnection()
        store = PostgresStore('unused', pool=FakePool(db))
        result = store.catalog_batches('ArJ IIT-JEE class 11', offset=50)
        self.assertEqual(result['total'], 0)
        count_query, params = db.calls[1]
        self.assertEqual(params, [' arj iit jee class 11 '])
        self.assertIn("strpos(' ' || trim(regexp_replace(lower(field.value)", count_query)
        self.assertNotIn('payload::text', count_query)
        self.assertNotIn('ArJ', count_query)
        self.assertEqual(db.calls[2][1], params + [50, 50])

    def test_punctuation_only_is_not_a_request_for_the_full_catalog(self):
        db = FakeConnection()
        PostgresStore('unused', pool=FakePool(db)).catalog_batches('---')
        self.assertIn('AND FALSE', db.calls[1][0])

    def test_test_series_search_matches_the_full_phrase_on_one_field(self):
        snapshot = {'observedAt':'2026-01-01', 'items':[
            {'name':'Sample JEE Test', 'categories':['IIT JEE']},
            {'name':'Sample Jeep Test', 'categories':['Other']},
            {'name':'Sample', 'categories':['JEE']},
        ]}
        db = FakeConnection()
        db.fetchone = lambda: {'snapshot':snapshot}
        store = PostgresStore('unused', pool=FakePool(db))
        self.assertEqual(store.catalog_test_series('sample jee')['items'], snapshot['items'][:1])
        self.assertEqual(len(store.catalog_test_series('JEE')['items']), 2)
        self.assertEqual(store.catalog_test_series('%')['items'], [])

    def test_length_and_offset_are_bounded(self):
        store = PostgresStore('unused', pool=FakePool(FakeConnection()))
        for value in ('x' * 121, None):
            with self.assertRaises(ValueError): store.catalog_batches(value)
        with self.assertRaises(ValueError): store.catalog_batches('batch', offset=-1)


if __name__ == '__main__':
    unittest.main()
