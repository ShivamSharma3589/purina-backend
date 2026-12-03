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
SESSION_ENGINE = "django.contrib.sessions.backends.signed_cookies"
SESSION_COOKIE_NAME = os.environ.get("SESSION_COOKIE_NAME", "")
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = IS_PRODUCTION
SESSION_COOKIE_AGE = int(os.environ.get("SESSION_MAX_AGE_SECONDS", 8 * 60 * 60))


AUTHENTICATION_BACKENDS: list[str] = []


# ── CORS ──────────────────────────────────────────────────────────
CORS_ALLOWED_ORIGINS = get_env_csv("CORS_ORIGINS", "http://localhost:5173")
CORS_ALLOW_CREDENTIALS = True
CORS_ALLOW_METHODS = ["GET", "POST", "DELETE", "OPTIONS"]
CORS_ALLOW_HEADERS = ["authorization", "content-type"]


# ── DRF ───────────────────────────────────────────────────────────
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "api.authentication.SessionOrBearerAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "api.permissions.IsAuthenticatedUser",
    ],
    "UNAUTHENTICATED_USER": None,
    "DEFAULT_RENDERER_CLASSES": [
        "rest_framework.renderers.JSONRenderer",
    ],
    "EXCEPTION_HANDLER": "api.exceptions.exception_handler",
}


# ── App-specific configuration ────────────────────────────────────
# `google_client_ids` is the *list* of accepted audiences for ID-token
# verification (Bearer path). `google_oauth_client_id` is the *single* string
# passed to authlib as the OAuth client_id. If the singular env var is not
# set, fall back to the first entry of the list so both paths keep working.
_google_client_ids = get_env_csv("GOOGLE_CLIENT_IDS")
_google_oauth_client_id = (
    os.environ.get("GOOGLE_OAUTH_CLIENT_ID")
    or (_google_client_ids[0] if _google_client_ids else None)
)

CIM_SETTINGS = {
    "app_env": APP_ENV,
    "is_production": IS_PRODUCTION,
    "cache_ttl": int(os.environ.get("CACHE_TTL", 300)),
    "frontend_base_url": os.environ.get("FRONTEND_BASE_URL", "http://localhost:5173"),
    "api_base_url": os.environ.get("API_BASE_URL", "http://localhost:8000"),
    "google_client_ids": _google_client_ids,
    "okta_issuer": os.environ.get("OKTA_ISSUER") or None,
    "okta_audience": os.environ.get("OKTA_AUDIENCE", "api://default"),
    "google_oauth_client_id": _google_oauth_client_id,
    "google_oauth_client_secret": os.environ.get("GOOGLE_OAUTH_CLIENT_SECRET") or None,
    "keywordtools_api_key": os.environ.get("KEYWORDTOOLS_API_KEY") or None,
    "anthropic_api_key": os.environ.get("ANTHROPIC_API_KEY") or None,
    # Explicit opt-in required to auto-provision the first Google sign-in
    # as an owner OR to accept the synthetic dev user in the auth layer.
    # Both default to False so a mis-set APP_ENV cannot silently become a
    # privilege-escalation path. Developers must set ALLOW_DEV_AUTH=true
    # in their local .env to keep the synthetic dev fallback.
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
