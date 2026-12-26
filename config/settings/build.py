"""Static assets only. Does not use any production credentials or network services."""
from secrets import token_urlsafe
from .base import *

SECRET_KEY = token_urlsafe(64)
DEBUG = False
STORAGES["staticfiles"]["BACKEND"] = "django.contrib.staticfiles.storage.ManifestStaticFilesStorage"
