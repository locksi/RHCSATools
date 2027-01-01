"""The part of tools/preflight.py that needs Django. Read-only; prints JSON and never prints settings values."""
import datetime as dt
import json

from django.conf import settings
from django.core import checks
from django.core.management.base import BaseCommand
from django.db import DatabaseError, connection
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone


def item(ident, title, status, detail, remedy=""):
    return {"id": ident, "category": "Application", "title": title, "status": status, "detail": detail,
            "remedy": "" if status == "PASS" else remedy}


def collect():
    found = checks.run_checks(include_deployment_checks=True)
    errors = [c for c in found if c.level >= checks.ERROR and not c.is_silenced()]
    warnings = [c for c in found if c.level == checks.WARNING and not c.is_silenced()]
    status = "FAIL" if errors else "WARNING" if warnings else "PASS"
    yield item("django_check", "Django deployment checks", status,
               f"{len(errors)} errors, {len(warnings)} warnings " + " ".join(c.id for c in [*errors, *warnings]),
               "Run: manage.py check --deploy")
    yield item("django_debug", "Debug mode is off", "FAIL" if settings.DEBUG else "PASS",
               "DEBUG is on" if settings.DEBUG else "DEBUG is off", "Use config.settings.production.")
    try:
        connection.ensure_connection()
    except DatabaseError as exc:
        yield item("database", "PostgreSQL connection", "FAIL", f"Cannot connect ({type(exc).__name__})",
                   "Check the database settings and that postgresql is running.")
        return
    postgres = connection.vendor == "postgresql"
    yield item("database", "PostgreSQL connection", "PASS" if postgres else "WARNING",
               "Connected" if postgres else f"Using {connection.vendor}", "Production expects PostgreSQL.")
    executor = MigrationExecutor(connection)
    pending = executor.migration_plan(executor.loader.graph.leaf_nodes())
    yield item("migrations", "Database migrations applied", "FAIL" if pending else "PASS",
               f"{len(pending)} not applied" if pending else "Up to date", "Run: manage.py migrate")
    if not pending:
        from apps.labs.models import LabJob

        stuck = LabJob.objects.filter(status=LabJob.Status.QUEUED,
                                      run_after__lt=timezone.now() - dt.timedelta(minutes=2)).count()
        yield item("queue", "No jobs waiting for a worker", "WARNING" if stuck else "PASS",
                   f"{stuck} queued for more than two minutes" if stuck else "Queue is clear",
                   "Check rhcsa-worker.")


class Command(BaseCommand):
    help = "Application checks for tools/preflight.py (JSON, read-only)."

    def handle(self, *args, **options):
        self.stdout.write(json.dumps(list(collect())))
