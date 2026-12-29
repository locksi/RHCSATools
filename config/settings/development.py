"""Local development. No hypervisor needed; labs are simulated and labelled as such."""
import os

from .base import *  # noqa: F403
from .base import BASE_DIR, postgres_database

RHCSA_ENV = "development"
RHCSA_SHOW_ROADMAP = True
DEBUG = True
SECRET_KEY = os.environ.get("RHCSA_SECRET_KEY", "development-only-not-secret")
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "[::1]"]
RHCSA_PROVIDER = os.environ.get("RHCSA_PROVIDER", "development")
RHCSA_DEV_PROVIDER_STATE = BASE_DIR / "var" / "dev-provider.json"
# Simulated operations are instant, so no worker is needed. Set to 0 to use `lab_worker`.
RHCSA_JOBS_INLINE = os.environ.get("RHCSA_JOBS_INLINE", "1") == "1"

if os.environ.get("RHCSA_DB_NAME"):
    DATABASES = {"default": postgres_database()}
else:
    # Open terminals check the database from their own threads: writers must wait, not fail.
    DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "db.sqlite3",
                             "OPTIONS": {"timeout": 20, "transaction_mode": "IMMEDIATE"}}}
