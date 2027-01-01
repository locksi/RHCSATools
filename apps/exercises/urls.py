from django.urls import path

from . import views

app_name = "exercises"
urlpatterns = [
    path("", views.catalogue, name="catalogue"),
    path("start/", views.start, name="start"),
    path("study/", views.study_report, name="study"),
    path("<int:attempt_id>/", views.workspace, name="workspace"),
    path("<int:attempt_id>/status/", views.status, name="status"),
    path("<int:attempt_id>/visual/", views.visual, name="visual"),
    path("<int:attempt_id>/observe/", views.observe_machine, name="observe"),
    path("<int:attempt_id>/help/<slug:action>/", views.help_action, name="help"),
    path("<int:attempt_id>/do/<slug:action>/", views.control, name="control"),
]
