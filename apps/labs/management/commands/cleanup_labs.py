from django.core.management.base import BaseCommand

from apps.labs.services import cleanup_expired


class Command(BaseCommand):
    help = "Destroy labs past their lifetime."

    def handle(self, *args, **options):
        destroyed, failed = cleanup_expired()
        self.stdout.write(f"destroyed={destroyed} failed={failed}")
