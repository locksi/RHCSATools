"""For running on the Fedora host: PostgreSQL and the real provider."""
import os

from .base import *  # noqa: F403
from .base import env, env_list, postgres_database

RHCSA_ENV = "integration"
DEBUG = False
SECRET_KEY = env("RHCSA_SECRET_KEY", "integration-test-key-not-for-production")
ALLOWED_HOSTS = env_list("RHCSA_ALLOWED_HOSTS", "localhost,127.0.0.1,testserver")
RHCSA_PROVIDER = os.environ.get("RHCSA_PROVIDER", "libvirt")
DATABASES = {"default": postgres_database()}
