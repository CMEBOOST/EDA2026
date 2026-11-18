from django.urls import path
from . import views

urlpatterns = [
    path('', views.get_labor_companies, name="labor"),
]