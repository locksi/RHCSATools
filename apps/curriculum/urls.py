from django.urls import path

from . import views

app_name = "curriculum"
urlpatterns = [
    path("", views.browser, name="browser"),
    path("map/", views.knowledge_map, name="map"),
    path("objectives/<str:code>/", views.objective_detail, name="objective"),
    path("skills/<str:slug>/", views.skill_detail, name="skill"),
]
