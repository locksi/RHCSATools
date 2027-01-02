from django.urls import path

from . import views

app_name = "exercises"
urlpatterns = [
    path("", views.catalogue, name="catalogue"),
    path("start/", views.start, name="start"),
    path("exam/", views.exam_home, name="exam"),
    path("exam/start/", views.exam_start, name="exam_start"),
    path("exam/<int:attempt_id>/", views.exam_result, name="exam_result"),
    path("exam/<int:attempt_id>/time/", views.exam_time, name="exam_time"),
    path("exam/<int:attempt_id>/mark/", views.exam_mark, name="exam_mark"),
    path("exam/<int:attempt_id>/confidence/", views.exam_rate, name="exam_rate"),
    path("study/", views.study_report, name="study"),
    path("<int:attempt_id>/", views.workspace, name="workspace"),
    path("<int:attempt_id>/status/", views.status, name="status"),
    path("<int:attempt_id>/visual/", views.visual, name="visual"),
    path("<int:attempt_id>/observe/", views.observe_machine, name="observe"),
    path("<int:attempt_id>/help/<slug:action>/", views.help_action, name="help"),
    path("<int:attempt_id>/do/<slug:action>/", views.control, name="control"),
]
