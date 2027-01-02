"""Settings shared by every environment. Environment modules override what differs."""
import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent.parent


def env(name, default=None):
    value = os.environ.get(name, default)
    if value is None:
        raise ImproperlyConfigured(f"Set the {name} environment variable")
    return value


def env_list(name, default=""):
    return [item.strip() for item in os.environ.get(name, default).split(",") if item.strip()]


def postgres_database():
    return {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env("RHCSA_DB_NAME", "rhcsa"),
        "USER": env("RHCSA_DB_USER", "rhcsa"),
        "PASSWORD": os.environ.get("RHCSA_DB_PASSWORD", ""),
        "HOST": os.environ.get("RHCSA_DB_HOST", ""),
        "PORT": os.environ.get("RHCSA_DB_PORT", ""),
    }


INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "apps.core",
    "apps.accounts",
    "apps.curriculum",
    "apps.labs",
    "apps.terminal",
    "apps.exercises",
    "apps.grading",
    "apps.academy",
    "apps.analytics",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "apps.core.middleware.ContentSecurityPolicyMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.auth.middleware.LoginRequiredMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "apps.exercises.middleware.ExamLockdownMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [BASE_DIR / "templates"],
    "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages",
        "apps.core.context_processors.shell",
    ]},
}]

PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
     "OPTIONS": {"min_length": 12}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
]
LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "analytics:dashboard"
LOGOUT_REDIRECT_URL = "accounts:login"

LANGUAGE_CODE = "en-us"
TIME_ZONE = "America/Jamaica"
USE_I18N = False
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]

SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
X_FRAME_OPTIONS = "DENY"
DATA_UPLOAD_MAX_MEMORY_SIZE = 1024 * 1024

# Virtualization. See docs/virtualization-security.md.
RHCSA_ENV = "base"
# Milestone names are for development; learners see plain "not available yet" wording.
RHCSA_SHOW_ROADMAP = False
RHCSA_PROVIDER = os.environ.get("RHCSA_PROVIDER", "libvirt")
# Lab hosts. A remote host is another entry whose socket is forwarded over SSH.
RHCSA_HOSTS = {"local": {
    "socket": os.environ.get("RHCSA_LABD_SOCKET", "/run/rhcsa-labd/labd.sock"),
    "token_file": os.environ.get("RHCSA_LABD_TOKEN_FILE", "/etc/rhcsa/labd.token"),
}}
RHCSA_DEFAULT_HOST = "local"
# Separates this installation's labs from others sharing a host (and from test runs).
RHCSA_INSTANCE_ID = os.environ.get("RHCSA_INSTANCE_ID", "default")
# Hard ceilings. The resource profile chosen in the interface applies within them.
RHCSA_LAB_LIMITS = {
    "max_active_labs_total": 2,
    "max_vms_per_lab": 4,
    "max_vcpus_per_vm": 4,
    "max_memory_mib_per_vm": 4096,
    "max_extra_disks_per_vm": 4,
    "max_disk_gib": 20,
    "lifetime_minutes_max": 480,
}
# Background jobs. Inline runs them inside the request (development and tests only).
RHCSA_JOBS_INLINE = False
RHCSA_TERMINAL = {
    "ticket_seconds": 30, "tickets_per_minute": 40, "auth_seconds": 10, "session_seconds": 4 * 3600,
    "sessions_per_user": 6, "recheck_seconds": 1.0, "message_bytes": 32 * 1024,
    "input_bytes_per_second": 16 * 1024, "input_burst_bytes": 64 * 1024, "messages_per_second": 200,
}
RHCSA_JOB_HEARTBEAT_SECONDS = 10
RHCSA_JOB_STALE_SECONDS = 90
RHCSA_WORKER_POLL_SECONDS = 1
RHCSA_BOOT_TIMEOUT_SECONDS = int(os.environ.get("RHCSA_BOOT_TIMEOUT_SECONDS", "300"))
RHCSA_BOOT_POLL_SECONDS = 3
