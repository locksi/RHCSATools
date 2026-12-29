from django.contrib.auth.views import LogoutView
from django.urls import path

from . import views

app_name = "accounts"
urlpatterns = [
    path("login/", views.LoginView.as_view(), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("password/", views.PasswordChangeView.as_view(), name="password"),
    path("settings/", views.settings_view, name="settings"),
    path("theme/", views.set_theme, name="theme"),
    path("profile/", views.profile_view, name="profile"),
    path("qualifications/<int:pk>/delete/", views.delete_qualification, name="delete_qualification"),
]
