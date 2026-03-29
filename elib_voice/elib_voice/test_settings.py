"""
test_settings.py
Used only for running tests locally without MySQL.
Usage: python manage.py test --settings=elib_voice.test_settings
"""

from elib_voice.settings import *  # noqa

# Override database to SQLite for tests
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME":   BASE_DIR / "test_db.sqlite3",
    }
}

# Speed up password hashing in tests
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.MD5PasswordHasher",
]

# Disable logging noise during tests
LOGGING = {}
