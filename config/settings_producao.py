import os

import dj_database_url

from .settings import *

DEBUG = False
SECRET_KEY = os.environ["DJANGO_SECRET_KEY"]
ALLOWED_HOSTS = [os.environ["DJANGO_ALLOWED_HOST"]]
STATIC_ROOT = BASE_DIR / "staticfiles"

database_url = os.environ.get("DATABASE_URL")

if database_url:
    DATABASES["default"] = dj_database_url.parse(
        database_url,
        ssl_require=True,
    )
else:
    DATABASES["default"]["NAME"] = os.environ.get(
        "DJANGO_DB_PATH", BASE_DIR / "db.sqlite3"
    )

if not EMAIL_HOST:
    EMAIL_BACKEND = "django.core.mail.backends.dummy.EmailBackend"

# Ative somente se o proxy de hospedagem sobrescrever X-Forwarded-Proto.
if os.environ.get("DJANGO_TRUST_HTTPS_PROXY") == "1":
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

SECURE_SSL_REDIRECT = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
