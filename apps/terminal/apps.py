from django.apps import AppConfig
from django.contrib.auth.signals import user_logged_out


class TerminalConfig(AppConfig):
    name = "apps.terminal"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self):
        from .services import revoke_on_logout

        user_logged_out.connect(revoke_on_logout, dispatch_uid="terminal-logout")
