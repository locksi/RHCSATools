from django.core.management.base import BaseCommand, CommandError

from apps.curriculum.services import active_version
from apps.exercises import coverage


class Command(BaseCommand):
    help = "Which skills have practical exercises and whether their mastery can be reached."

    def add_arguments(self, parser):
        parser.add_argument("--markdown", action="store_true")

    def handle(self, *args, **options):
        version = active_version()
        if not version:
            raise CommandError("Import the curriculum first: python manage.py import_curriculum")
        data = coverage.report(version)
        if options["markdown"]:
            self.stdout.write(coverage.markdown(data), ending="")
            return
        for row in data["rows"]:
            if row["graded"]:
                self.stdout.write(f"{row['status']:10} {row['slug']:22} {row['graded']:2} scenarios  "
                                  f"{'; '.join(row['missing'])}")
        self.stdout.write(str(data["totals"]))
