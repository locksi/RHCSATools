from django.contrib.auth.decorators import login_not_required
from django.db import connection
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET

from .navigation import PLANNED


@require_GET
def planned(request, section):
    title, icon_name, milestone, description = PLANNED[section]
    return render(request, "core/planned.html", {
        "active": section, "title": title, "icon_name": icon_name,
        "milestone": milestone, "description": description,
    })


@login_not_required
@require_GET
def health(request):
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
    return JsonResponse({"status": "ok"})
