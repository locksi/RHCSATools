from django.apps import AppConfig


class GradingConfig(AppConfig):
    name = "apps.grading"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self):
        from apps.labs import jobs

        from . import observe, services

        jobs.register("grade", services.run_grading, services.grading_failed)
        jobs.register("recover", services.run_recovery, services.recovery_failed)
        jobs.register("observe", observe.run, observe.failed)
