from datetime import datetime, timezone
import tempfile
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from scripts import sync_catalog
from src.catalog_schedule import IST, refreshed_today


class CatalogScheduleTests(unittest.TestCase):
    def test_primary_backup_and_late_runs_check_the_same_ist_day(self):
        store = Mock()
        for instant in ('2026-12-31T20:45:00+00:00', '2026-12-31T22:45:00+00:00',
                        '2027-01-01T01:41:09+00:00', '2027-01-01T03:14:55+00:00'):
            with self.subTest(instant=instant):
                store.daily_refresh_complete.return_value = False
                now = datetime.fromisoformat(instant)
                self.assertFalse(refreshed_today(store, now))
                store.daily_refresh_complete.assert_called_with(datetime(2027, 1, 1, tzinfo=IST), datetime(2027, 1, 2, tzinfo=IST))
                store.daily_refresh_complete.return_value = True
                self.assertTrue(refreshed_today(store, now))

    def test_schedule_preflight_does_not_begin_a_second_crawl(self):
        with tempfile.TemporaryDirectory() as folder, \
                    patch.object(sync_catalog, 'REPO', Path(folder)), \
                    patch.object(sync_catalog, 'connect') as connect, \
                    patch.object(sync_catalog, 'CatalogStore') as store, \
                    patch.object(sync_catalog, 'refreshed_today', return_value=True), \
                    patch.object(sync_catalog.public_catalog, 'configure') as configure, \
                    patch.object(sync_catalog, 'write_health_summary'), \
                    patch.dict(sync_catalog.os.environ, {
                        'SST_CATALOG_DATABASE_URL':'synthetic', 'SST_SUPABASE_PROJECT_REF':'a' * 20, 'SST_PW_ORG_ID':'a' * 24,
                    }), \
                    patch.object(sync_catalog.sys, 'argv', ['sync_catalog.py', '--write-db', '--scheduled']):
            self.assertEqual(sync_catalog.main(), 0)
            store.return_value.start.assert_not_called()
            configure.assert_not_called()
            connect.return_value.close.assert_called_once()
