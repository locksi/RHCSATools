import json

from django.core.exceptions import ValidationError
from django.http import JsonResponse
from django.views.decorators.http import require_POST

from . import services


@require_POST
def ticket(request):
    """A CSRF-protected POST returns a one-time ticket. It is never put in a URL."""
    try:
        body = json.loads(request.body[:1000])
        token = services.issue_ticket(request.user, request.session.session_key, body["lab"],
                                      str(body["machine"]), str(body["port"]))
    except services.TerminalDenied as exc:
        return JsonResponse({"error": str(exc)}, status=403)
    except (ValueError, KeyError, TypeError, ValidationError):
        return JsonResponse({"error": "Bad request."}, status=400)
    response = JsonResponse({"ticket": token})
    response["Cache-Control"] = "no-store"
    return response
