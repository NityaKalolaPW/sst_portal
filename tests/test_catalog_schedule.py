from datetime import datetime, timezone
import tempfile
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from scripts import sync_catalog
from src.catalog_schedule import IST, scheduled_refresh


class CatalogScheduleTests(unittest.TestCase):
    def test_primary_backup_and_delayed_start_convert_from_utc(self):
        store = Mock()
        store.daily_refresh_complete.return_value = False
        for instant in ('2026-12-30T20:45:00+00:00', '2026-12-30T22:45:00+00:00', '2026-12-31T01:18:47+00:00'):
            with self.subTest(instant=instant):
                self.assertEqual(scheduled_refresh(store, datetime.fromisoformat(instant)), 'ready')
        store.daily_refresh_complete.assert_called_with(datetime(2026, 12, 31, tzinfo=IST), datetime(2027, 1, 1, tzinfo=IST))

    def test_late_run_is_visible_unless_both_feeds_already_refreshed(self):
        store = Mock()
        store.daily_refresh_complete.return_value = False
        cutoff = datetime(2026, 12, 31, 1, 30, tzinfo=timezone.utc)
        self.assertEqual(scheduled_refresh(store, cutoff), 'outside_window')
        store.daily_refresh_complete.return_value = True
        self.assertEqual(scheduled_refresh(store, cutoff), 'already_fresh')

    def test_schedule_preflight_does_not_begin_a_second_crawl(self):
        for decision, expected in (('already_fresh', 0), ('outside_window', 1)):
            with self.subTest(decision=decision), tempfile.TemporaryDirectory() as folder, \
                    patch.object(sync_catalog, 'REPO', Path(folder)), \
                    patch.object(sync_catalog, 'connect') as connect, \
                    patch.object(sync_catalog, 'CatalogStore') as store, \
                    patch.object(sync_catalog, 'scheduled_refresh', return_value=decision), \
                    patch.object(sync_catalog.public_catalog, 'configure') as configure, \
                    patch.object(sync_catalog, 'write_health_summary'), \
                    patch.dict(sync_catalog.os.environ, {
                        'SST_CATALOG_DATABASE_URL':'synthetic', 'SST_SUPABASE_PROJECT_REF':'a' * 20, 'SST_PW_ORG_ID':'a' * 24,
                    }), \
                    patch.object(sync_catalog.sys, 'argv', ['sync_catalog.py', '--write-db', '--scheduled']):
                self.assertEqual(sync_catalog.main(), expected)
                store.return_value.start.assert_not_called()
                configure.assert_not_called()
                connect.return_value.close.assert_called_once()
