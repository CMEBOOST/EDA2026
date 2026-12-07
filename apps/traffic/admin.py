from django.contrib import admin

from .models import TrafficReading, TrafficSensor, TrafficSyncMeta


@admin.register(TrafficSensor)
class TrafficSensorAdmin(admin.ModelAdmin):
    list_display = (
        "sensor_id",
        "road_name_th",
        "direction_th",
        "province_name_th",
        "lanes",
        "speed_limit_kmh",
        "installed_date",
        "removed_date",
    )
    list_filter = ("province_name_th", "road_class", "sensor_type")
    search_fields = ("sensor_id", "road_name_th", "direction_th")


@admin.register(TrafficReading)
class TrafficReadingAdmin(admin.ModelAdmin):
    list_display = (
        "sensor",
        "period_start",
        "period_end",
        "car_count",
        "motorcycle_count",
        "heavy_vehicle_count",
        "avg_speed_kmh",
    )
    list_filter = ("sensor",)


@admin.register(TrafficSyncMeta)
class TrafficSyncMetaAdmin(admin.ModelAdmin):
    list_display = ("province", "year", "sensor_count", "reading_count", "synced_at")
