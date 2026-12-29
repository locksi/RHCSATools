from django.urls import path

from . import views
from .navigation import PLANNED

app_name = "core"
urlpatterns = [path("healthz/", views.health, name="health")] + [
    path(f"{section}/", views.planned, {"section": section}, name=section) for section in PLANNED
]
