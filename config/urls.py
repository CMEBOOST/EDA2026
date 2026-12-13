"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path, include
from django.conf import settings

urlpatterns = [
    path('admin/', admin.site.urls),
    #ให้เป็น root เว็ปเด้อตัวนี้เป็นโจทย์ห้ามแก้
    path('', include("apps.realestate.urls")),
    path('integration/', include("apps.integration.urls")),
    path('labor/', include("apps.labor.urls")),
    path('villages/', include("apps.villages.urls")),
    path('pos/', include("apps.pos.urls")),
    path('weather/', include("apps.weather.urls")),
    path('traffic/', include("apps.traffic.urls")),
    path('telco/', include("apps.telco.urls")),
    path('registry/', include("apps.registry.urls")),
    path('hospital/', include("apps.hospital.urls")),
    path('fire/', include("apps.fire.urls")),
]

if settings.DEBUG:
    # Include django_browser_reload URLs only in DEBUG mode
    urlpatterns += [
        path("__reload__/", include("django_browser_reload.urls")),
    ]