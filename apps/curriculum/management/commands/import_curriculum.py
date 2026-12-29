from django.core.management.base import BaseCommand, CommandError

from apps.curriculum.services import CurriculumError, import_curriculum


class Command(BaseCommand):
    help = "Import curriculum/*.yaml into the database (safe to run repeatedly)."

    def handle(self, *args, **options):
        try:
            version, created = import_curriculum()
        except CurriculumError as exc:
            raise CommandError(str(exc)) from exc
        verb = "Imported" if created else "Already imported"
        self.stdout.write(
            f"{verb} {version.slug}: {sum(c.objectives.count() for c in version.categories.all())} "
            f"objectives, {version.skills.count()} skills")
