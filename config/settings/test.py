"""Automated tests. SQLite by default; set RHCSA_DB_NAME to run on PostgreSQL."""
import os
import tempfile

from .development import *  # noqa: F403

RHCSA_ENV = "test"
RHCSA_SHOW_ROADMAP = False
DEBUG = False
RHCSA_PROVIDER = "development"
RHCSA_DEV_PROVIDER_STATE = None  # in memory
RHCSA_JOBS_INLINE = True
RHCSA_JOB_HEARTBEAT_SECONDS = 0  # no background threads inside tests
RHCSA_BOOT_POLL_SECONDS = 0
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
if os.environ.get("RHCSA_DB_NAME"):
    DATABASES["default"]["TEST"] = {"NAME": "test_" + os.environ["RHCSA_DB_NAME"]}  # noqa: F405
else:
    # A file, not :memory:. SQLite's shared in-memory database fails at once on a locked table,
    # which the browser tests (server threads plus open terminals) would hit at random.
    DATABASES["default"]["TEST"] = {"NAME": os.path.join(tempfile.gettempdir(), f"rhcsa-test-{os.getpid()}.sqlite3")}  # noqa: F405
