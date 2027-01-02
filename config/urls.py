from django.urls import include, path

urlpatterns = [
    path("", include("apps.analytics.urls")),
    path("", include("apps.core.urls")),
    path("account/", include("apps.accounts.urls")),
    path("learn/", include("apps.curriculum.urls")),
    path("academy/", include("apps.academy.urls")),
    path("labs/", include("apps.labs.urls")),
    path("terminal/", include("apps.terminal.urls")),
    path("exercises/", include("apps.exercises.urls")),
    path("", include("apps.grading.urls")),
]
