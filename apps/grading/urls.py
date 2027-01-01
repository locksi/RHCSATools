from django.urls import path

from . import views

app_name = "grading"
urlpatterns = [
    path("mistakes/", views.mistakes, name="mistakes"),
    path("mistakes/<int:mistake_id>/cause/", views.cause, name="cause"),
    path("reviews/", views.reviews, name="reviews"),
    path("reviews/recall/", views.recall_rate, name="recall"),
    path("notes/", views.note, name="note"),
    path("compare/", views.compare, name="compare"),
    path("exercises/<int:attempt_id>/submit/", views.submit, name="submit"),
    path("exercises/<int:attempt_id>/cancel-grading/", views.cancel, name="cancel"),
    path("exercises/<int:attempt_id>/submissions/<int:number>/explain/", views.explain, name="explain"),
    path("exercises/<int:attempt_id>/recover/", views.recover, name="recover"),
]
