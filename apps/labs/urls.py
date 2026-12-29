from django.urls import path

from . import views

app_name = "labs"
urlpatterns = [
    path("", views.home, name="home"),
    path("create/", views.create, name="create"),
    path("<uuid:lab_id>/<slug:name>/", views.action, name="action"),
    path("host/", views.host, name="host"),
    path("host/check/", views.host_check, name="host_check"),
    path("host/upload/", views.host_upload, name="host_upload"),
]
