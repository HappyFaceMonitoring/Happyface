"""
Test settings for the Happyface4 core package.

Derives from the main settings but:

* requires no external services: PostgreSQL -> SQLite (in-memory),
  Redis cache -> LocMemCache;
* strips the HF4-Analyses modules from INSTALLED_APPS (loaded from
  analyses_list.yaml by the main settings) so no submodule models/data
  sources are needed to run core-package tests;
* redirects all logging to the console so the rotating file handler
  (../logging/logfile) is not triggered during test runs;
* sets a minimal HF4_HOSTS so the main settings' ALLOWED_HOSTS line works
  without environment variables.
"""

import os
import tempfile

os.environ.setdefault("HF4_HOSTS", "testserver")

# The base settings open HF4-Analyses/analyses_list.yaml at import time.
# Point them at an empty stub so core-package tests never need the
# HF4-Analyses submodule checked out (INSTALLED_APPS is pinned to core apps
# below anyway).
_analyses_stub = tempfile.NamedTemporaryFile(
    mode="w", suffix=".yaml", prefix="hf4_analyses_stub_", delete=False
)
_analyses_stub.write("[]\n")
_analyses_stub.close()
os.environ["HF4_ANALYSES_LIST"] = _analyses_stub.name

from .settings import *  # noqa: E402,F401,F403  (noqa: base settings wildcard import)

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
    }
}

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
    }
}

# Core apps only — analyses from HF4-Analyses/analyses_list.yaml are dropped.
INSTALLED_APPS = [
    "commands.apps.CommandsConfig",
    "django.contrib.postgres",
    "django.contrib.staticfiles",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.auth",
    "rest_framework",
    "Happyface4.apps.Happyface4Config",
]

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "standard": {
            "format": "[%(asctime)s] %(levelname)s [%(name)s:%(lineno)s] %(message)s",
            "datefmt": "%d/%b/%Y %H:%M:%S",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "level": "INFO",
            "formatter": "standard",
        },
    },
    "loggers": {
        "django": {"handlers": ["console"], "level": "WARNING", "propagate": True},
        "getData": {"handlers": ["console"], "level": "INFO", "propagate": True},
        "Happyface4": {"handlers": ["console"], "level": "INFO", "propagate": True},
    },
}
