from django.urls import path

from . import views

urlpatterns = [
    path("", views.integration, name="integration"),
    path("data-handling/", views.data_handling, name="integration_data_handling"),
]
