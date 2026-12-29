"""Deployment behind Nginx with TLS. Fails closed when configuration is missing."""
from .base import *  # noqa: F403
from .base import env, env_list, postgres_database

RHCSA_ENV = "production"
DEBUG = False
SECRET_KEY = env("RHCSA_SECRET_KEY")
ALLOWED_HOSTS = env_list("RHCSA_ALLOWED_HOSTS")
CSRF_TRUSTED_ORIGINS = env_list("RHCSA_CSRF_TRUSTED_ORIGINS")
RHCSA_PROVIDER = "libvirt"
DATABASES = {"default": postgres_database()}

SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = 3600
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "INFO"},
}
