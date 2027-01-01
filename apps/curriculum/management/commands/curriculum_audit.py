from django.core.management.base import BaseCommand, CommandError

from apps.curriculum.data import ROOT
from apps.exercises import audit


class Command(BaseCommand):
    help = "Audit the curriculum content and regenerate the documents computed from it. Needs no database."

    def add_arguments(self, parser):
        parser.add_argument("--write", action="store_true", help="write the generated documents")
        parser.add_argument("--check", action="store_true", help="fail if a generated document is out of date")

    def handle(self, *args, **options):
        for heading, found in audit.problems().items():
            self.stdout.write(f"{heading}: {len(found) or 'none'}")
            for line in found if options["verbosity"] > 1 else found[:5]:
                self.stdout.write(f"  - {line}")
            if options["verbosity"] < 2 and len(found) > 5:
                self.stdout.write(f"  ... {len(found) - 5} more (-v 2 shows all)")
        stale = []
        for path, render in audit.DOCUMENTS.items():
            text, target = render(), ROOT / path
            if options["write"]:
                target.write_text(text, encoding="utf-8")
            elif not target.exists() or target.read_text(encoding="utf-8") != text:
                stale.append(path)
        if options["check"] and stale:
            raise CommandError(f"Out of date: {', '.join(stale)}. Run: python manage.py curriculum_audit --write")
