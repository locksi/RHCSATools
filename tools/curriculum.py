"""Audit the curriculum and regenerate its documents. Same as `python manage.py curriculum_audit`.

Usage:
    python tools/curriculum.py          # audit and regenerate the documents
    python tools/curriculum.py --check  # audit; fail if a document is out of date
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.development")

from apps.curriculum.data import load, validate  # noqa: E402,F401 (used by tools/test_curriculum.py)

if __name__ == "__main__":
    from django.core.management import execute_from_command_line

    execute_from_command_line(["manage.py", "curriculum_audit", "--check" if "--check" in sys.argv else "--write"])
