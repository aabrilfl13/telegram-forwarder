"""Django settings. The web app reads the same database as the forwarder (`DATABASE_URL`)."""

import os
from pathlib import Path
from urllib.parse import unquote, urlsplit

from dotenv import load_dotenv

load_dotenv()

APP_DIR = Path(__file__).resolve().parent.parent
DEBUG = os.getenv("DJANGO_DEBUG") == "1"
SECRET_KEY = os.getenv("DJANGO_SECRET_KEY") or ("dev-only" if DEBUG else None)
if not SECRET_KEY:
    raise RuntimeError("Set DJANGO_SECRET_KEY (or DJANGO_DEBUG=1 for local development)")
ALLOWED_HOSTS = os.getenv("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
CSRF_TRUSTED_ORIGINS = [o for o in os.getenv("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",") if o]


def _database(url: str) -> dict:
    """Django settings for a SQLAlchemy URL like `sqlite+aiosqlite:///path` or `postgresql+asyncpg://...`."""
    u = urlsplit(url)
    if u.scheme.startswith("sqlite"):
        return {"ENGINE": "django.db.backends.sqlite3", "NAME": url.split(":///", 1)[1], "OPTIONS": {"timeout": 20}}
    return {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": u.path.lstrip("/"),
        "USER": unquote(u.username or ""),
        "PASSWORD": unquote(u.password or ""),
        "HOST": u.hostname or "",
        "PORT": u.port or "",
    }


DATABASES = {"default": _database(os.getenv("DATABASE_URL") or f"sqlite:///{APP_DIR / 'data' / 'messages.db'}")}

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "web",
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

# Google login through Supabase. Without SUPABASE_URL the report is open to anyone who reaches it.
SUPABASE_URL = os.getenv("SUPABASE_URL", "").rstrip("/")
SUPABASE_PUBLISHABLE_KEY = os.getenv("SUPABASE_PUBLISHABLE_KEY", "")
SITE_URL = os.getenv("SITE_URL", "").rstrip("/")
LOGIN_ALLOWED_EMAILS = {e.strip().lower() for e in os.getenv("LOGIN_ALLOWED_EMAILS", "").split(",") if e.strip()}
if SUPABASE_URL:
    if not (SUPABASE_PUBLISHABLE_KEY and SITE_URL and LOGIN_ALLOWED_EMAILS):
        raise RuntimeError("SUPABASE_URL also needs SUPABASE_PUBLISHABLE_KEY, SITE_URL and LOGIN_ALLOWED_EMAILS")
    MIDDLEWARE.append("django.contrib.auth.middleware.LoginRequiredMiddleware")
    AUTHENTICATION_BACKENDS = ["django.contrib.auth.backends.ModelBackend", "web.login.GoogleBackend"]
    LOGIN_URL = "login"

ROOT_URLCONF = "web.urls"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]
WSGI_APPLICATION = "web.wsgi.application"

LANGUAGE_CODE = "es"
TIME_ZONE = os.getenv("SUMMARY_TZ", "Europe/Madrid")
USE_TZ = True
STATIC_URL = "static/"
STATIC_ROOT = APP_DIR / "staticfiles"
DEFAULT_AUTO_FIELD = "django.db.models.AutoField"
