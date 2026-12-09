from django.contrib import admin

from .models import FireIncident, FireStation, FireSyncMeta


@admin.register(FireStation)
class FireStationAdmin(admin.ModelAdmin):
    list_display = (
        "station_id",
        "station_name",
        "province_name_th",
        "fire_engines",
        "latitude",
        "longitude",
    )
    list_filter = ("province_name_th",)
    search_fields = ("station_id", "station_name")


@admin.register(FireIncident)
class FireIncidentAdmin(admin.ModelAdmin):
    list_display = (
        "incident_id",
        "reported_at",
        "station",
        "incident_type",
        "cause",
        "report_channel",
        "response_minutes",
        "damage_baht",
        "cluster_primary_id",
        "is_duplicate_report",
        "coords_swapped",
    )
    list_filter = (
        "station",
        "incident_type",
        "cause",
        "report_channel",
        "is_duplicate_report",
        "coords_swapped",
    )
    search_fields = ("incident_id", "cluster_primary_id", "incident_type", "cause")


@admin.register(FireSyncMeta)
class FireSyncMetaAdmin(admin.ModelAdmin):
    list_display = (
        "province",
        "year",
        "fetched_months",
        "station_count",
        "incident_count",
        "unique_event_count",
        "synced_at",
    )
