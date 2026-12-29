import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.production")

django_application = get_asgi_application()

from apps.terminal.websocket import application as terminal_application  # noqa: E402 - needs Django set up


async def application(scope, receive, send):
    if scope["type"] == "websocket":
        await terminal_application(scope, receive, send)
    else:
        await django_application(scope, receive, send)
