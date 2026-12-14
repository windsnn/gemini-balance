import os
import ssl
import sys
import tempfile
import unittest
from unittest.mock import MagicMock

os.environ.setdefault("DATABASE_TYPE", "sqlite")
os.environ.setdefault("SQLITE_DATABASE", "test_db")

if "databases" not in sys.modules:
    sys.modules["databases"] = MagicMock()

from app.config.config import Settings
from app.database.connection import (
    build_database_url,
    create_mysql_ssl_context,
    get_async_database_kwargs,
    get_mysql_engine_kwargs,
)


class TestMySQLSSLAndPoolConfig(unittest.TestCase):
    """Test cases for MySQL SSL/TLS context and connection pool settings"""

    def _make_mysql_settings(self, **overrides) -> Settings:
        base = {
            "DATABASE_TYPE": "mysql",
            "MYSQL_HOST": "gateway01.us-west-2.prod.aws.tidbcloud.com",
            "MYSQL_PORT": 4000,
            "MYSQL_USER": "2abc.root",
            "MYSQL_PASSWORD": "p@ss:word/123",
            "MYSQL_DATABASE": "test",
        }
        base.update(overrides)
        return Settings(**base)

    def test_ssl_disabled_by_default(self):
        s = self._make_mysql_settings()
        self.assertFalse(s.MYSQL_SSL)
        self.assertIsNone(create_mysql_ssl_context(s))

        engine_kwargs = get_mysql_engine_kwargs(s)
        self.assertNotIn("connect_args", engine_kwargs)
        self.assertEqual(engine_kwargs["pool_recycle"], 240)

        db_kwargs = get_async_database_kwargs(s)
        self.assertNotIn("ssl", db_kwargs)
        self.assertEqual(db_kwargs["min_size"], 1)
        self.assertEqual(db_kwargs["max_size"], 20)
        self.assertEqual(db_kwargs["pool_recycle"], 240)

    def test_ssl_enabled_default_verification(self):
        s = self._make_mysql_settings(MYSQL_SSL=True)
        ctx = create_mysql_ssl_context(s)
        self.assertIsInstance(ctx, ssl.SSLContext)
        self.assertEqual(ctx.minimum_version, ssl.TLSVersion.TLSv1_2)
        self.assertTrue(ctx.check_hostname)
        self.assertEqual(ctx.verify_mode, ssl.CERT_REQUIRED)

        engine_kwargs = get_mysql_engine_kwargs(s)
        self.assertIn("connect_args", engine_kwargs)
        self.assertIsInstance(engine_kwargs["connect_args"]["ssl"], ssl.SSLContext)

        db_kwargs = get_async_database_kwargs(s)
        self.assertIn("ssl", db_kwargs)
        self.assertIsInstance(db_kwargs["ssl"], ssl.SSLContext)

    def test_ssl_enabled_without_cert_verification(self):
        s = self._make_mysql_settings(MYSQL_SSL=True, MYSQL_SSL_VERIFY_CERT=False)
        ctx = create_mysql_ssl_context(s)
        self.assertIsInstance(ctx, ssl.SSLContext)
        self.assertFalse(ctx.check_hostname)
        self.assertEqual(ctx.verify_mode, ssl.CERT_NONE)

    def test_invalid_ca_file_raises(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            missing_ca = os.path.join(tmpdir, "nonexistent_ca.pem")
            s = self._make_mysql_settings(MYSQL_SSL=True, MYSQL_SSL_CA=missing_ca)
            with self.assertRaises(FileNotFoundError):
                create_mysql_ssl_context(s)

    def test_url_encoding_and_custom_pool_params(self):
        s = self._make_mysql_settings(
            MYSQL_POOL_MIN_SIZE=2,
            MYSQL_POOL_MAX_SIZE=10,
            MYSQL_POOL_RECYCLE=180,
        )
        url = build_database_url(s)
        self.assertEqual(
            url,
            "mysql+pymysql://2abc.root:p%40ss%3Aword%2F123@gateway01.us-west-2.prod.aws.tidbcloud.com:4000/test",
        )
        db_kwargs = get_async_database_kwargs(s)
        self.assertEqual(db_kwargs["min_size"], 2)
        self.assertEqual(db_kwargs["max_size"], 10)
        self.assertEqual(db_kwargs["pool_recycle"], 180)


if __name__ == "__main__":
    unittest.main()
