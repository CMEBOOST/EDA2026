from django.contrib import admin

from .models import RegistryEstablishment, RegistryHoliday, RegistrySyncMeta


@admin.register(RegistryEstablishment)
class RegistryEstablishmentAdmin(admin.ModelAdmin):
    list_display = (
        "source_seq",
        "store_name",
        "registration_no",
        "branch_no",
        "entity_type",
        "tsic_code",
        "business_type_th",
        "subdistrict_th",
        "status",
        "registered_date",
    )
    list_filter = ("status", "entity_type", "tsic_code", "district_th", "subdistrict_th")
    search_fields = ("store_name", "owner_name", "registration_no", "branch_no", "address_th")


@admin.register(RegistryHoliday)
class RegistryHolidayAdmin(admin.ModelAdmin):
    list_display = ("holiday_date", "holiday_name", "holiday_type")
    list_filter = ("holiday_type",)
    search_fields = ("holiday_name",)


@admin.register(RegistrySyncMeta)
class RegistrySyncMetaAdmin(admin.ModelAdmin):
    list_display = (
        "province",
        "holiday_year",
        "establishment_count",
        "holiday_count",
        "synced_at",
    )
