import os
import subprocess
import sys
import unittest


class SettingsEnvironmentTests(unittest.TestCase):
    def run_settings_import(self, **overrides):
        environment = os.environ.copy()
        keys = (
            "DJANGO_SECRET_KEY", "DJANGO_DEBUG", "DJANGO_ALLOWED_HOSTS", "DJANGO_HTTPS", "DB_ENGINE",
            "DB_NAME", "DB_USER", "DB_PASSWORD", "DB_HOST", "DB_PORT",
        )
        for key in keys:
            environment.pop(key, None)
        environment.update(overrides)
        return subprocess.run(
            [
                sys.executable,
                "-c",
                "import config.settings; print(config.settings.DATABASES['default']['ENGINE']); "
                "print(config.settings.STORAGES['staticfiles']['BACKEND']); "
                "print(config.settings.MIDDLEWARE); "
                "print(getattr(config.settings, 'SECURE_PROXY_SSL_HEADER', None)); "
                "print(config.settings.SECURE_REDIRECT_EXEMPT)",
            ],
            capture_output=True,
            text=True,
            env=environment,
            check=False,
        )

    def test_production_settings_reject_missing_secret_and_hosts(self):
        missing_secret = self.run_settings_import(
            DJANGO_DEBUG="False",
            DJANGO_ALLOWED_HOSTS="sgr.example.cl",
        )
        self.assertNotEqual(missing_secret.returncode, 0)
        self.assertIn("DJANGO_SECRET_KEY", missing_secret.stderr)

        missing_hosts = self.run_settings_import(
            DJANGO_DEBUG="False",
            DJANGO_SECRET_KEY="test-only-secret",
        )
        self.assertNotEqual(missing_hosts.returncode, 0)
        self.assertIn("DJANGO_ALLOWED_HOSTS", missing_hosts.stderr)

    def test_production_https_on_by_default_without_django_https(self):
        """D-12: con DEBUG=False y sin DJANGO_HTTPS, HTTPS queda activo."""
        environment = os.environ.copy()
        for key in ("DJANGO_HTTPS", "DB_ENGINE", "DB_NAME", "DB_USER", "DB_PASSWORD", "DB_HOST", "DB_PORT"):
            environment.pop(key, None)
        environment.update(
            DJANGO_DEBUG="False",
            DJANGO_SECRET_KEY="test-only-secret-long-enough-for-settings-import",
            DJANGO_ALLOWED_HOSTS="sgr.example.cl",
            DB_ENGINE="mysql",
            DB_NAME="sgr_test",
            DB_USER="sgr_user",
            DB_PASSWORD="test-only-password",
            DB_HOST="db.example.test",
        )
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                "import config.settings as s; "
                "print(s.SESSION_COOKIE_SECURE, s.CSRF_COOKIE_SECURE, s.SECURE_SSL_REDIRECT, s.SECURE_HSTS_SECONDS)",
            ],
            capture_output=True,
            text=True,
            env=environment,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        cookie_sesion, cookie_csrf, redireccion, hsts = result.stdout.split()
        self.assertEqual((cookie_sesion, cookie_csrf, redireccion), ("True", "True", "True"))
        self.assertGreater(int(hsts), 0)

    def test_production_settings_load_with_https_and_proxy_configuration(self):
        result = self.run_settings_import(
            DJANGO_DEBUG="False",
            DJANGO_HTTPS="True",
            DJANGO_SECRET_KEY="test-only-secret-long-enough-for-settings-import",
            DJANGO_ALLOWED_HOSTS="sgr.example.cl",
            DB_ENGINE="mysql",
            DB_NAME="sgr_test",
            DB_USER="sgr_user",
            DB_PASSWORD="test-only-password",
            DB_HOST="db.example.test",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("HTTP_X_FORWARDED_PROTO", result.stdout)
        self.assertIn("health/", result.stdout)

    def test_production_settings_without_https_keep_http_working(self):
        # Desde D-12, el modo solo HTTP se pide de forma explícita con DJANGO_HTTPS=False.
        result = self.run_settings_import(
            DJANGO_DEBUG="False",
            DJANGO_HTTPS="False",
            DJANGO_SECRET_KEY="test-only-secret-long-enough-for-settings-import",
            DJANGO_ALLOWED_HOSTS="sgr.example.cl",
            DB_ENGINE="mysql",
            DB_NAME="sgr_test",
            DB_USER="sgr_user",
            DB_PASSWORD="test-only-password",
            DB_HOST="db.example.test",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("HTTP_X_FORWARDED_PROTO", result.stdout)

    def test_production_settings_reject_missing_or_sqlite_database_engine(self):
        for engine in (None, "sqlite"):
            with self.subTest(engine=engine):
                overrides = {
                    "DJANGO_DEBUG": "False",
                    "DJANGO_SECRET_KEY": "test-only-secret-long-enough-for-settings-import",
                    "DJANGO_ALLOWED_HOSTS": "sgr.example.cl",
                }
                if engine is not None:
                    overrides["DB_ENGINE"] = engine
                result = self.run_settings_import(**overrides)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("DB_ENGINE=mysql", result.stderr)

    def test_mysql_settings_reject_missing_connection_variables(self):
        result = self.run_settings_import(DB_ENGINE="mysql")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("DB_HOST", result.stderr)

    def test_static_files_use_compressed_manifest_storage_and_whitenoise(self):
        result = self.run_settings_import(DJANGO_DEBUG="True")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("whitenoise.storage.CompressedManifestStaticFilesStorage", result.stdout)
        self.assertIn("whitenoise.middleware.WhiteNoiseMiddleware", result.stdout)

    def test_development_settings_use_sqlite_by_default(self):
        result = self.run_settings_import(DJANGO_DEBUG="True")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("django.db.backends.sqlite3", result.stdout)

if __name__ == "__main__":
    unittest.main()


class TestStorageTests(unittest.TestCase):
    """CP-ACT-012: la suite no depende de `collectstatic` (D-066)."""

    def _backend(self, argv):
        codigo = (
            f"import sys; sys.argv = {argv!r}; import config.settings as s; "
            "print(s.STORAGES['staticfiles']['BACKEND'])"
        )
        env = os.environ.copy()
        for key in ("DJANGO_DEBUG", "DB_ENGINE", "AWS_STORAGE_BUCKET_NAME"):
            env.pop(key, None)
        r = subprocess.run([sys.executable, "-c", codigo], capture_output=True, text=True, env=env, check=False)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip()

    def test_tests_usan_storage_sin_manifiesto(self):
        self.assertEqual(
            self._backend(["manage.py", "test"]),
            "django.contrib.staticfiles.storage.StaticFilesStorage",
        )

    def test_runserver_mantiene_manifiesto(self):
        self.assertEqual(
            self._backend(["manage.py", "runserver"]),
            "whitenoise.storage.CompressedManifestStaticFilesStorage",
        )
