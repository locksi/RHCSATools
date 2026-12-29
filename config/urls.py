from django.urls import include, path

urlpatterns = [
    path("", include("apps.analytics.urls")),
    path("", include("apps.core.urls")),
    path("account/", include("apps.accounts.urls")),
    path("learn/", include("apps.curriculum.urls")),
    path("labs/", include("apps.labs.urls")),
]
