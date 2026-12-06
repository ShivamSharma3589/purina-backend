"""Django settings for config project."""
from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv
from core.utils import get_env_csv, get_env_bool

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

APP_ENV = os.environ.get("APP_ENV", "development")
IS_PRODUCTION = APP_ENV == "production"

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "dev-only-change-me")
SESSION_SECRET = os.environ.get("SESSION_SECRET", SECRET_KEY)
if IS_PRODUCTION and SESSION_SECRET in ("", "dev-only-change-me"):
    raise RuntimeError("SESSION_SECRET must be changed from the default in production.")

DEBUG = not IS_PRODUCTION
ALLOWED_HOSTS = get_env_csv("ALLOWED_HOSTS", "localhost,127.0.0.1")

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "django.contrib.sessions",
    "django.contrib.staticfiles",
    "corsheaders",
    "rest_framework",
    "api",
    "django.contrib.postgres",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "api.middleware.SecurityHeadersMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {"context_processors": []},
    },
]


# ── Database ──────────────────────────────────────────────────────
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql", 
        "NAME": os.environ.get("DB_NAME", "devcim"), 
        "USER": os.environ.get("DB_USER", "postgres"), 
        "PASSWORD": os.environ.get("DB_PASSWORD", ""), 
        "HOST": os.environ.get("DB_HOST", "localhost"), 
        "PORT": os.environ.get("DB_PORT", "5432")
    }
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
USE_TZ = True
TIME_ZONE = "UTC"
LANGUAGE_CODE = "en-us"

STATIC_URL = "/static/"


# ── Sessions ──────────────────────────────────────────────────────
# Server-side sessions: the cookie holds only a key, so logout (and an
# admin deleting the row) revokes a session immediately.
SESSION_ENGINE = "django.contrib.sessions.backends.db"
SESSION_COOKIE_NAME = os.environ.get("SESSION_COOKIE_NAME") or "cim_session"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = IS_PRODUCTION
SESSION_COOKIE_AGE = int(os.environ.get("SESSION_MAX_AGE_SECONDS", 8 * 60 * 60))
# Sliding window: every request rewrites the expiry, so an active user is
# not signed out mid-session. Idle sessions still die after SESSION_COOKIE_AGE.
SESSION_SAVE_EVERY_REQUEST = True


# Sign-in goes through the BFF OAuth flow, never django.contrib.auth.
AUTHENTICATION_BACKENDS: list[str] = []


# ── CORS ──────────────────────────────────────────────────────────
CORS_ALLOWED_ORIGINS = get_env_csv("CORS_ORIGINS", "http://localhost:5173")
CORS_ALLOW_CREDENTIALS = True
CORS_ALLOW_METHODS = ["GET", "POST", "DELETE", "OPTIONS"]
CORS_ALLOW_HEADERS = ["content-type", "x-csrftoken"]


# ── CSRF ──────────────────────────────────────────────────────────
# DRF marks its views csrf_exempt, so the check itself lives in
# `api.authentication.SessionAuthentication`. These settings only shape the
# token cookie: the SPA reads it and echoes it back in `X-CSRFToken`.
CSRF_COOKIE_HTTPONLY = False
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SECURE = IS_PRODUCTION
CSRF_TRUSTED_ORIGINS = CORS_ALLOWED_ORIGINS


# ── DRF ───────────────────────────────────────────────────────────
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "api.authentication.SessionAuthentication",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "auth": os.environ.get("AUTH_RATE_LIMIT", "30/min")
    },
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "UNAUTHENTICATED_USER": None,
    "DEFAULT_RENDERER_CLASSES": [
        "rest_framework.renderers.JSONRenderer",
    ],
    "EXCEPTION_HANDLER": "api.exceptions.exception_handler",
}


# ── App-specific configuration ────────────────────────────────────
CIM_SETTINGS = {
    "app_env": APP_ENV,
    "is_production": IS_PRODUCTION,
    "cache_ttl": int(os.environ.get("CACHE_TTL", 300)),
    "frontend_base_url": os.environ.get("FRONTEND_BASE_URL", "http://localhost:5173"),
    "api_base_url": os.environ.get("API_BASE_URL", "http://localhost:8000"),
    "google_oauth_client_id": os.environ.get("GOOGLE_OAUTH_CLIENT_ID") or None,
    "google_oauth_client_secret": os.environ.get("GOOGLE_OAUTH_CLIENT_SECRET") or None,
    "keywordtools_api_key": os.environ.get("KEYWORDTOOLS_API_KEY") or None,
    "anthropic_api_key": os.environ.get("ANTHROPIC_API_KEY") or None,
    "bigquery_project_id": os.environ.get("BIGQUERY_PROJECT_ID") or None,
    "bigquery_dataset": os.environ.get("BIGQUERY_DATASET") or None,
    "bigquery_location": os.environ.get("BIGQUERY_LOCATION") or None,
    "bigquery_max_bytes_billed": int(
        os.environ.get("BIGQUERY_MAX_BYTES_BILLED", 5 * 1024**3)
    ),
    "bigquery_timeout_seconds": float(
        os.environ.get("BIGQUERY_TIMEOUT_SECONDS", 30)
    ),
    # Both default to False, so a mis-set APP_ENV alone can never become a
    # privilege-escalation path. See `api/services/users.py`.
    "allow_dev_auth": get_env_bool("ALLOW_DEV_AUTH", False),
    "allow_auto_provision_owner": get_env_bool("ALLOW_AUTO_PROVISION_OWNER", False),
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {
        "cim": {"handlers": ["console"], "level": "INFO"},
        "django.request": {"handlers": ["console"], "level": "ERROR"},
    },
}
