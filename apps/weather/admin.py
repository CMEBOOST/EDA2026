from django.contrib import admin

from .models import WeatherDaily, WeatherStation, WeatherSyncMeta


@admin.register(WeatherStation)
class WeatherStationAdmin(admin.ModelAdmin):
    list_display = (
        "station_id",
        "station_name",
        "province_name_th",
        "district_th",
        "opened_date",
        "closed_date",
        "has_pm25_sensor",
    )
    list_filter = ("province_name_th", "has_pm25_sensor")
    search_fields = ("station_id", "station_name", "district_th")


@admin.register(WeatherDaily)
class WeatherDailyAdmin(admin.ModelAdmin):
    list_display = (
        "station",
        "obs_date",
        "temp_max_c",
        "temp_min_c",
        "rainfall_mm",
        "pm25_ugm3",
    )
    list_filter = ("station",)
    date_hierarchy = "obs_date"


@admin.register(WeatherSyncMeta)
class WeatherSyncMetaAdmin(admin.ModelAdmin):
    list_display = ("province", "year", "station_count", "daily_count", "synced_at")
