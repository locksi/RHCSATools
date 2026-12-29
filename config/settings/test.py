"""Automated tests. SQLite by default; set RHCSA_DB_NAME to run on PostgreSQL."""
import os

from .development import *  # noqa: F403

RHCSA_ENV = "test"
DEBUG = False
RHCSA_PROVIDER = "development"
RHCSA_DEV_PROVIDER_STATE = None  # in memory
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
if os.environ.get("RHCSA_DB_NAME"):
    DATABASES["default"]["TEST"] = {"NAME": "test_" + os.environ["RHCSA_DB_NAME"]}  # noqa: F405
