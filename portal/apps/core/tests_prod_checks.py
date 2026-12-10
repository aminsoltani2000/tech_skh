from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase

from config.prod_checks import validate_production

PG = "django.db.backends.postgresql"
SQLITE = "django.db.backends.sqlite3"
REDIS = "redis://127.0.0.1:6379/1"


class ProdChecksTests(SimpleTestCase):
    def test_redis_and_postgres_pass(self):
        validate_production(redis_url=REDIS, db_engine=PG)  # بدون خطا

    def test_postgis_engine_passes(self):
        validate_production(redis_url=REDIS, db_engine="django.contrib.gis.db.backends.postgis")

    def test_missing_redis_stops_startup(self):
        with self.assertRaises(ImproperlyConfigured) as cm:
            validate_production(redis_url="", db_engine=PG)
        self.assertIn("REDIS_URL", str(cm.exception))

    def test_blank_redis_counts_as_missing(self):
        with self.assertRaises(ImproperlyConfigured):
            validate_production(redis_url="   ", db_engine=PG)

    def test_none_redis_counts_as_missing(self):
        with self.assertRaises(ImproperlyConfigured):
            validate_production(redis_url=None, db_engine=PG)

    def test_sqlite_stops_startup(self):
        with self.assertRaises(ImproperlyConfigured) as cm:
            validate_production(redis_url=REDIS, db_engine=SQLITE)
        self.assertIn("PostgreSQL", str(cm.exception))

    def test_escape_hatches_are_explicit_and_independent(self):
        validate_production(redis_url="", db_engine=SQLITE, allow_local_cache=True, allow_sqlite=True)
        with self.assertRaises(ImproperlyConfigured):  # فقط یکی از دو مجوز کافی نیست
            validate_production(redis_url="", db_engine=SQLITE, allow_local_cache=True)
        with self.assertRaises(ImproperlyConfigured):
            validate_production(redis_url="", db_engine=SQLITE, allow_sqlite=True)

    def test_message_explains_how_to_fix(self):
        with self.assertRaises(ImproperlyConfigured) as cm:
            validate_production(redis_url="", db_engine=PG)
        self.assertIn("ALLOW_LOCAL_CACHE", str(cm.exception))
