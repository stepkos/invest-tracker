"""Django settings for invest-tracker.

Every value that differs between environments comes from `config.env.AppSettings`,
the typed interface for environment variables. See `.env.example` for the full list.
"""

import datetime as dt

from django.templatetags.static import static
from django.urls import reverse_lazy
from import_export.formats.base_formats import CSV, XLSX

from config.env import BASE_DIR, AppSettings
from config.logging import setup_logging
from config.unfold import SIDEBAR, TABS

app_settings = AppSettings()

SECRET_KEY = app_settings.secret_key.get_secret_value()
DEBUG = app_settings.debug
ALLOWED_HOSTS = app_settings.allowed_hosts
CSRF_TRUSTED_ORIGINS = app_settings.csrf_trusted_origins

INSTALLED_APPS = [
    "unfold",
    "unfold.contrib.import_export",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django_celery_beat",
    "django_celery_results",
    "import_export",
    "modules.core",
    "modules.portfolio",
    "modules.pricing",
    "modules.bonds",
    "modules.valuation",
    "modules.dashboard",
    "modules.scheduling",
    "modules.backup",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": app_settings.postgres_db,
        "USER": app_settings.postgres_user,
        "PASSWORD": app_settings.postgres_password.get_secret_value(),
        "HOST": app_settings.postgres_host,
        "PORT": app_settings.postgres_port,
    },
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Europe/Warsaw"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Behind Coolify's reverse proxy (Traefik/Caddy) TLS ends at the proxy.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
if not DEBUG:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_SSL_REDIRECT = app_settings.secure_ssl_redirect
    # The container health check calls /health/ over plain HTTP.
    SECURE_REDIRECT_EXEMPT = [r"^health/$"]
    SECURE_HSTS_SECONDS = app_settings.secure_hsts_seconds

setup_logging(level=app_settings.log_level)

# Optional link to the Flower UI in the sidebar (local Docker Compose only).
FLOWER_URL = app_settings.flower_url
# Read by the catch_up_prices command, which docker-entrypoint.sh runs on server start.
FETCH_PRICES_ON_STARTUP = app_settings.fetch_prices_on_startup

COINGECKO_API_KEY = (
    app_settings.coingecko_api_key.get_secret_value() if app_settings.coingecko_api_key else ""
)

# Celery: Redis broker, schedules and results in the database (edited and read in the admin).
CELERY_BROKER_URL = f"redis://{app_settings.redis_host}:{app_settings.redis_port}/0"
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True
CELERY_RESULT_BACKEND = "django-db"
CELERY_RESULT_EXTENDED = True  # keep task name, args and worker next to the result
CELERY_RESULT_EXPIRES = dt.timedelta(days=90)  # beat purges older results daily
CELERY_TASK_TRACK_STARTED = True
CELERY_WORKER_SEND_TASK_EVENTS = True  # for Flower
CELERY_TASK_SEND_SENT_EVENT = True
CELERY_TASK_TIME_LIMIT = 60 * 60
CELERY_TIMEZONE = TIME_ZONE
CELERY_BEAT_SCHEDULER = "django_celery_beat.schedulers:DatabaseScheduler"
CELERY_WORKER_HIJACK_ROOT_LOGGER = False  # keep the format from config.logging
DJANGO_CELERY_BEAT_TZ_AWARE = USE_TZ

# Spreadsheet import and export on admin lists (django-import-export): CSV and Excel only,
# each import in one transaction and previewed before it is saved.
IMPORT_EXPORT_FORMATS = [CSV, XLSX]
IMPORT_EXPORT_USE_TRANSACTIONS = True

UNFOLD = {
    "SITE_TITLE": "Invest Tracker",
    "SITE_HEADER": "Invest Tracker",
    "SITE_URL": reverse_lazy("admin:index"),
    "SITE_FAVICONS": [
        {
            "rel": "icon",
            "type": "image/svg+xml",
            "href": lambda request: static("core/favicon.svg"),
        },
        {
            # PNG fallback with transparent rounded corners for browsers without SVG icons (Safari).
            "rel": "icon",
            "type": "image/png",
            "sizes": "96x96",
            "href": lambda request: static("core/favicon-96x96.png"),
        },
        {
            # Safari asks for this PNG (opaque, full-bleed; iOS rounds the corners).
            "rel": "apple-touch-icon",
            "sizes": "180x180",
            "href": lambda request: static("core/apple-touch-icon.png"),
        },
    ],
    "SHOW_HISTORY": True,
    "SHOW_VIEW_ON_SITE": False,
    "DASHBOARD_CALLBACK": "modules.dashboard.views.dashboard_callback",
    "ENVIRONMENT": "config.unfold.environment",
    "ENVIRONMENT_TITLE_PREFIX": "config.unfold.environment_title_prefix",
    "COMMAND": {"search_models": True, "show_history": True},
    "SIDEBAR": SIDEBAR,
    "TABS": TABS,
}
