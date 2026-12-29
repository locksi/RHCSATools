import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def django_check(module, extra_env):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("RHCSA_", "DJANGO_"))}
    env.update(extra_env, DJANGO_SETTINGS_MODULE=module)
    return subprocess.run([sys.executable, "-m", "django", "check", "--deploy"],
                          cwd=ROOT, env=env, capture_output=True, text=True)


def test_production_refuses_to_start_without_a_secret():
    done = django_check("config.settings.production", {"RHCSA_ALLOWED_HOSTS": "lab.example"})
    assert done.returncode != 0 and "RHCSA_SECRET_KEY" in done.stderr


def test_production_uses_the_real_provider_even_if_asked_otherwise():
    code = ("import django; django.setup(); from django.conf import settings; "
            "print(settings.RHCSA_PROVIDER, settings.DEBUG)")
    env = {**os.environ, "DJANGO_SETTINGS_MODULE": "config.settings.production",
           "RHCSA_SECRET_KEY": "x" * 60, "RHCSA_ALLOWED_HOSTS": "lab.example",
           "RHCSA_PROVIDER": "development"}
    done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True)
    assert done.stdout.split() == ["libvirt", "False"], done.stderr


def test_production_deploy_check():
    done = django_check("config.settings.production",
                        {"RHCSA_SECRET_KEY": "k3y-" + "abcdefghij" * 6, "RHCSA_ALLOWED_HOSTS": "lab.example"})
    assert done.returncode == 0, done.stderr
    # HSTS subdomains and preload are deliberately left to the site owner.
    for line in done.stderr.splitlines():
        if "security.W" in line:
            assert "W005" in line or "W021" in line, line
