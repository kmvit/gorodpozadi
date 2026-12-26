from django.core.exceptions import ImproperlyConfigured
from django.core.validators import DomainNameValidator

from .base import *


def required(key):
    value = environ.get(key, "").strip()
    if not value:
        raise ImproperlyConfigured(f"Missing environment variable: {key}")
    return value


DEBUG = False
SECRET_KEY = required("DJANGO_SECRET_KEY")
if len(SECRET_KEY) < 50 or len(set(SECRET_KEY)) < 5 or SECRET_KEY.startswith("django-insecure-"):
    raise ImproperlyConfigured("Set a unique production DJANGO_SECRET_KEY (50+ characters).")
DOMAIN = required("SITE_DOMAIN").lower()
DomainNameValidator(accept_idna=False)(DOMAIN)
ALLOWED_HOSTS = [DOMAIN]
WAGTAILADMIN_BASE_URL = f"https://{DOMAIN}"
CSRF_TRUSTED_ORIGINS = [WAGTAILADMIN_BASE_URL]
for key in ("POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_HOST"):
    required(key)
DATABASES["default"].update(CONN_MAX_AGE=60, CONN_HEALTH_CHECKS=True)
CACHES = {"default": {"BACKEND": "django.core.cache.backends.redis.RedisCache",
                      "LOCATION": required("REDIS_CACHE_URL"), "KEY_PREFIX": "gorodpozadi"}}
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = True
SECURE_HSTS_SECONDS = int(environ.get("HSTS_SECONDS", "3600"))
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = True
SESSION_COOKIE_HTTPONLY = True
X_FRAME_OPTIONS = "DENY"
STORAGES["staticfiles"]["BACKEND"] = "django.contrib.staticfiles.storage.ManifestStaticFilesStorage"
EDITORIAL_REMOTE_ONLY = True
WAGTAILDOCS_SERVE_METHOD = "serve_view"
DEFAULT_FROM_EMAIL = environ.get("DEFAULT_FROM_EMAIL") or f"noreply@{DOMAIN}"
EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
EMAIL_HOST = environ.get("EMAIL_HOST", "")
EMAIL_PORT = int(environ.get("EMAIL_PORT", "587"))
EMAIL_USE_SSL = environ.get("EMAIL_USE_SSL") == "1"
EMAIL_USE_TLS = not EMAIL_USE_SSL
EMAIL_HOST_USER = environ.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = environ.get("EMAIL_HOST_PASSWORD", "")
EMAIL_TIMEOUT = 15
REGISTRATION_ENABLED = bool(EMAIL_HOST) and environ.get("ENABLE_REGISTRATION") == "1"
RELEASE_SHA = required("RELEASE_SHA")
