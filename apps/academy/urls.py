from django.urls import path

from . import views

app_name = "academy"
urlpatterns = [
    path("", views.home, name="home"),
    path("lessons/<slug:slug>/", views.lesson, name="lesson"),
    path("lessons/<slug:slug>/update/", views.update, name="update"),
    path("commands/", views.library, name="commands"),
    path("commands/practise/", views.practise, name="practise"),
    path("commands/<str:name>/", views.command, name="command"),
    path("commands/<str:name>/bookmark/", views.mark, name="mark"),
]
