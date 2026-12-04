from django.contrib import admin

from .models import Village, VillageSyncMeta


@admin.register(Village)
class VillageAdmin(admin.ModelAdmin):
    list_display = (
        "village_code",
        "name",
        "moo",
        "subdistrict",
        "district",
        "population",
        "avg_income_per_person",
        "low_income_households",
        "data_year",
        "updated_at",
    )
    list_filter = ("province", "district", "subdistrict", "data_year")
    search_fields = ("village_code", "name", "subdistrict", "district")


@admin.register(VillageSyncMeta)
class VillageSyncMetaAdmin(admin.ModelAdmin):
    list_display = (
        "province",
        "total_raw_villages",
        "kept_villages",
        "year_2568_count",
        "synced_at",
    )
