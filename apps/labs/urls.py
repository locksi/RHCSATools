from django.urls import path

from . import views

app_name = "labs"
urlpatterns = [
    path("", views.home, name="home"),
    path("status/", views.status, name="status"),
    path("platform/", views.platform, name="platform"),
    path("platform/policy/", views.policy, name="policy"),
    path("platform/cleanup/", views.cleanup, name="cleanup"),
    path("create/", views.create, name="create"),
    path("jobs/<uuid:job_id>/cancel/", views.cancel_job, name="cancel_job"),
    path("jobs/<uuid:job_id>/retry/", views.retry_job, name="retry_job"),
    path("<uuid:lab_id>/<slug:name>/", views.action, name="action"),
    path("host/", views.host, name="host"),
    path("host/check/", views.host_check, name="host_check"),
    path("host/upload/", views.host_upload, name="host_upload"),
]
