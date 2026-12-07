from django.contrib import admin

from .models import TelcoFootfall, TelcoSyncMeta, TelcoTower


@admin.register(TelcoTower)
class TelcoTowerAdmin(admin.ModelAdmin):
    list_display = (
        "tower_id",
        "province_code",
        "operator",
        "technology",
        "installed_date",
        "latitude",
        "longitude",
    )
    list_filter = ("province_code", "operator", "technology")
    search_fields = ("tower_id", "operator")


@admin.register(TelcoFootfall)
class TelcoFootfallAdmin(admin.ModelAdmin):
    list_display = ("tower", "hour_start", "active_users")
    list_filter = ("tower",)


@admin.register(TelcoSyncMeta)
class TelcoSyncMetaAdmin(admin.ModelAdmin):
    list_display = (
        "province_code",
        "year",
        "tower_count",
        "reading_count",
        "fetched_files",
        "synced_at",
    )
