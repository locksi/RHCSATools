from django.urls import path

from . import views

app_name = "terminal"
urlpatterns = [path("ticket/", views.ticket, name="ticket")]
