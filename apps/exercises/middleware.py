"""While a mock exam runs, learning material is closed. The terminal and its documentation stay open."""

from django.contrib import messages
from django.shortcuts import redirect

from . import exams

# Pages that teach, explain earlier mistakes or show solutions.
CLOSED = ("/academy/", "/learn/", "/mistakes/", "/reviews/", "/notes/", "/compare/")


class ExamLockdownMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated and request.path.startswith((*CLOSED, "/exercises/")):
            exams.enforce(request.user)
            attempt = exams.running(request.user)
            if attempt and request.path.startswith(CLOSED):
                messages.error(request, "Closed during the exam. Use the documentation on the machine.")
                return redirect("exercises:workspace", attempt.pk)
        return self.get_response(request)
