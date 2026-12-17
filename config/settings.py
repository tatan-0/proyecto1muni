"""Configuración de desarrollo y producción para el SGR municipal."""

from datetime import timedelta
import os
import sys
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


def env_bool(name, default=False):
    return os.environ.get(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


DEBUG = env_bool("DJANGO_DEBUG", True)
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "").strip()
if not SECRET_KEY:
    if not DEBUG:
        raise ImproperlyConfigured("DJANGO_SECRET_KEY debe configurarse cuando DJANGO_DEBUG=False.")
    SECRET_KEY = "django-insecure-local-development-only-not-for-production"

allowed_hosts_env = os.environ.get("DJANGO_ALLOWED_HOSTS", "").strip()
if not DEBUG and not allowed_hosts_env:
    raise ImproperlyConfigured("DJANGO_ALLOWED_HOSTS debe configurarse cuando DJANGO_DEBUG=False.")
ALLOWED_HOSTS = [host.strip() for host in allowed_hosts_env.split(",") if host.strip()]
if DEBUG and not ALLOWED_HOSTS:
    ALLOWED_HOSTS = ["localhost", "127.0.0.1", "[::1]"]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "drf_spectacular",
    "gestion.apps.GestionConfig",
    "storages",
    "api.apps.ApiConfig",
]

LOGIN_URL = "gestion:login"
LOGIN_REDIRECT_URL = "gestion:dashboard"
LOGOUT_REDIRECT_URL = "gestion:login"

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "gestion.middleware.CambioClaveObligatorioMiddleware",
    "gestion.middleware.AuditarAccesoDenegadoMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "gestion.context_processors.sgr_roles",
            ],
        },
    },
]
WSGI_APPLICATION = "config.wsgi.application"

db_engine = os.environ.get("DB_ENGINE", "sqlite").strip().lower()
if not DEBUG and db_engine != "mysql":
    raise ImproperlyConfigured("DB_ENGINE=mysql debe configurarse cuando DJANGO_DEBUG=False.")

if db_engine == "mysql":
    mysql_required = ("DB_NAME", "DB_USER", "DB_PASSWORD", "DB_HOST")
    missing_mysql = [name for name in mysql_required if not os.environ.get(name, "").strip()]
    if missing_mysql:
        raise ImproperlyConfigured(
            "Faltan variables de conexión MySQL: " + ", ".join(missing_mysql)
        )
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.mysql",
            "NAME": os.environ.get("DB_NAME", ""),
            "USER": os.environ.get("DB_USER", ""),
            "PASSWORD": os.environ.get("DB_PASSWORD", ""),
            "HOST": os.environ.get("DB_HOST", ""),
            "PORT": os.environ.get("DB_PORT", "3306"),
            "OPTIONS": {"charset": "utf8mb4"},
        }
    }
elif db_engine == "sqlite":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }
else:
    raise ImproperlyConfigured("DB_ENGINE solo admite 'sqlite' o 'mysql'.")

# Solo al ejecutar la suite de pruebas: hasher rápido para no gastar minutos en PBKDF2.
if len(sys.argv) > 1 and sys.argv[1] == "test":
    PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "es-cl"
TIME_ZONE = "America/Santiago"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
    },
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# HTTPS is on by default when DEBUG=False (secure cookies, redirect and HSTS).
# A server without a certificate yet must set DJANGO_HTTPS=False explicitly.
# In development (DEBUG=True) it stays off unless DJANGO_HTTPS=True.
USE_HTTPS = env_bool("DJANGO_HTTPS", not DEBUG)

SESSION_COOKIE_SECURE = USE_HTTPS
CSRF_COOKIE_SECURE = USE_HTTPS
SECURE_SSL_REDIRECT = USE_HTTPS
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
SECURE_HSTS_SECONDS = 31_536_000 if USE_HTTPS else 0
SECURE_HSTS_INCLUDE_SUBDOMAINS = USE_HTTPS
if USE_HTTPS:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_REDIRECT_EXEMPT = [r"^health/$"]

# Sesión (D-073): se cierra tras SGR_SESION_MINUTOS sin actividad (30 por defecto) y al cerrar el navegador.
# Cada petición renueva el plazo, así que solo expira si la persona deja de usar el sistema.
SESION_MINUTOS = int(os.environ.get("SGR_SESION_MINUTOS", "30"))
SESSION_COOKIE_AGE = SESION_MINUTOS * 60
SESSION_SAVE_EVERY_REQUEST = True
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
SESSION_COOKIE_HTTPONLY = True
# Recuperar contraseña (D-081): el enlace del correo vence en una hora y sirve una sola vez.
PASSWORD_RESET_TIMEOUT = 60 * 60

# Configuración de correo para recuperación de contraseña.
if os.environ.get("EMAIL_HOST"):
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    EMAIL_HOST = os.environ["EMAIL_HOST"]
    EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
    EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", True)
    EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
    EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
else:
    # En desarrollo local el correo se imprime en la consola donde corre runserver.
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"

DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "sgr@localhost")

MEDIA_URL = "/media/"
MEDIA_ROOT = Path(BASE_DIR) / "media"          # solo para desarrollo local
FILE_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024  # 5 MB

# Si está definido el bucket (producción en AWS), las fotos van a S3.
# Si no, se guardan en la carpeta media/ local.
if os.environ.get("AWS_STORAGE_BUCKET_NAME"):
    STORAGES = {
        "default": {
            "BACKEND": "storages.backends.s3.S3Storage",
            "OPTIONS": {
                "bucket_name": os.environ["AWS_STORAGE_BUCKET_NAME"],
                "region_name": os.environ.get("AWS_S3_REGION_NAME", "us-east-1"),
                "querystring_auth": True,      # URLs firmadas y temporales
                "default_acl": None,
                "file_overwrite": False,
            },
        },
        "staticfiles": {
            "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
        },
    }


# Durante `manage.py test` se usa el almacenamiento de estáticos sin manifiesto (D-066):
# así las pruebas no dependen de haber ejecutado `collectstatic` antes.
TESTING = len(sys.argv) > 1 and sys.argv[1] == "test"
if TESTING:
    STORAGES = {
        **STORAGES,
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }
    import warnings

    warnings.filterwarnings("ignore", message="No directory at", category=UserWarning)

# Limitación de intentos de inicio de sesión (por usuario + IP y por IP), en la caché de Django.
# En producción con varios workers de Gunicorn conviene una caché compartida (ver README · Limitaciones).
LOGIN_MAX_INTENTOS = int(os.environ.get("SGR_LOGIN_MAX_INTENTOS", "5"))
LOGIN_MAX_INTENTOS_IP = int(os.environ.get("SGR_LOGIN_MAX_INTENTOS_IP", "20"))
LOGIN_BLOQUEO_SEGUNDOS = int(os.environ.get("SGR_LOGIN_BLOQUEO_SEGUNDOS", "900"))

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ("rest_framework_simplejwt.authentication.JWTAuthentication",),
    "DEFAULT_PERMISSION_CLASSES": ("api.permissions.IsSGRUser",),
    "DEFAULT_RENDERER_CLASSES": ("rest_framework.renderers.JSONRenderer",),
    "DEFAULT_PARSER_CLASSES": ("rest_framework.parsers.JSONParser",),
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "api.exceptions.custom_exception_handler",
    "DEFAULT_PAGINATION_CLASS": "api.pagination.PaginacionEstandar",
    "PAGE_SIZE": 20,
    "DEFAULT_THROTTLE_CLASSES": (
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
    ),
    "DEFAULT_THROTTLE_RATES": {
        "anon": "60/min",
        "user": "300/min",
        "token": "10/min",
    },
    "NUM_PROXIES": int(os.environ["API_NUM_PROXIES"]) if os.environ.get("API_NUM_PROXIES", "").strip() else None,
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=int(os.environ.get("JWT_ACCESS_MINUTES", "15"))),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=int(os.environ.get("JWT_REFRESH_DAYS", "1"))),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": True,
    "ALGORITHM": "HS256",
    "SIGNING_KEY": SECRET_KEY,
    "AUTH_HEADER_TYPES": ("Bearer",),
    "AUTH_TOKEN_CLASSES": ("rest_framework_simplejwt.tokens.AccessToken",),
}

SPECTACULAR_SETTINGS = {
    "TITLE": "API RESTful del SGR - Municipalidad de La Serena",
    "DESCRIPTION": (
        "API del Sistema de Gestión de Resultados (SGR).\n\n"
        "**Autenticación:** obtén un par de tokens en `POST /api/token/`, pulsa **Authorize** y pega "
        "el *access token* (sin la palabra Bearer). Renueva con `POST /api/token/refresh/`.\n\n"
        "**Roles:** ADMINISTRADOR ve y modifica todos los campos; DELEGADO y FUNCIONARIO ven solo campos "
        "públicos/operacionales (sin teléfonos, correos, domicilios legales ni registros)."
    ),
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,
    "SORT_OPERATIONS": False,
    "SWAGGER_UI_SETTINGS": {
        "deepLinking": True,
        "persistAuthorization": True,
        "displayOperationId": False,
    },
    "TAGS": [
        {"name": "Autenticación JWT", "description": "Obtención, renovación y revocación de tokens."},
        {"name": "Funcionarios (Mantenedor 1)", "description": "CRUD de funcionarios con datos sensibles por rol."},
        {"name": "Organizaciones comunitarias (Mantenedor 2)", "description": "CRUD de organizaciones con campos sensibles por rol."},
        {"name": "Gestiones (Transacción)", "description": "Transacción del negocio: registro de gestiones."},
    ],
}

# Registro de errores (D-089): sin esto, con DEBUG=False Django solo envía los errores 500 por correo a
# ADMINS (vacío) y se pierden. Se escriben en stderr, que gunicorn y systemd guardan en journalctl.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "sgr": {"format": "{asctime} {levelname} {name}: {message}", "style": "{"},
    },
    "handlers": {
        "stderr": {"class": "logging.StreamHandler", "formatter": "sgr"},
    },
    "loggers": {
        "django.request": {"handlers": ["stderr"], "level": "ERROR", "propagate": False},
        "django.security": {"handlers": ["stderr"], "level": "WARNING", "propagate": False},
        "gestion": {"handlers": ["stderr"], "level": os.environ.get("SGR_LOG_LEVEL", "WARNING"), "propagate": False},
        "api": {"handlers": ["stderr"], "level": os.environ.get("SGR_LOG_LEVEL", "WARNING"), "propagate": False},
    },
}
