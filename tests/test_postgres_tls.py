import hashlib
from pathlib import Path
import ssl
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from deployment.postgres_store import PostgresStore, postgres_tls_options


class PostgresTlsTests(unittest.TestCase):
    def test_default_ca_is_the_supabase_trust_anchor_and_loads(self):
        with patch.dict('os.environ', {'PGSSLROOTCERT': ''}):
            options = postgres_tls_options()
        ca = Path(options['sslrootcert'])
        self.assertEqual(hashlib.sha256(ca.read_bytes()).hexdigest(),
                         '700723581420dd1ac98fd7e9ac529f0ef210eadcaf87fc868a3ad7d114c2f3b7')
        context = ssl.create_default_context(cafile=str(ca))
        self.assertTrue(context.check_hostname)
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)

    def test_explicit_ca_override_still_requires_full_verification(self):
        with tempfile.TemporaryDirectory() as directory:
            ca = Path(directory) / 'operator-ca.crt'
            ca.write_bytes(b'synthetic-operator-file')
            with patch.dict('os.environ', {'PGSSLROOTCERT': str(ca)}):
                options = postgres_tls_options()
            self.assertEqual(options, {'sslmode': 'verify-full', 'sslrootcert': str(ca.resolve())})

    def test_missing_ca_override_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict('os.environ', {'PGSSLROOTCERT': str(Path(directory) / 'missing.crt')}):
                with self.assertRaises(RuntimeError):
                    postgres_tls_options()

    def test_pool_options_override_insecure_dsn_tls_flags(self):
        factory = Mock()
        modules = {'psycopg': SimpleNamespace(), 'psycopg.rows': SimpleNamespace(dict_row=object()),
                   'psycopg_pool': SimpleNamespace(ConnectionPool=factory)}
        with patch.dict('sys.modules', modules), patch.dict('os.environ', {'PGSSLROOTCERT': ''}):
            PostgresStore('postgresql://synthetic.example/postgres?sslmode=disable&sslrootcert=untrusted.crt')
        options = factory.call_args.kwargs['kwargs']
        self.assertEqual(options['sslmode'], 'verify-full')
        self.assertEqual(Path(options['sslrootcert']).name, 'prod-ca-2021.crt')
        self.assertTrue(Path(options['sslrootcert']).is_file())
        factory.return_value.open.assert_called_once_with(wait=False)
