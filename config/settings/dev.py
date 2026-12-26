from .base import *

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = True

# SECURITY WARNING: keep the secret key used in production secret!
from secrets import token_urlsafe

_dev_key = BASE_DIR / ".dev-secret"
SECRET_KEY = environ.get("DJANGO_SECRET_KEY") or (
    _dev_key.read_text().strip() if _dev_key.is_file() else token_urlsafe(64)
)

# SECURITY WARNING: define the correct hosts in production!
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "[::1]"]

EMAIL_BACKEND = "django.core.mail.backends.filebased.EmailBackend"
EMAIL_FILE_PATH = BASE_DIR / ".local-mail"


try:
    from .local import *
except ImportError:
    pass
