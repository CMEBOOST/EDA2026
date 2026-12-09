from django.contrib import admin

from .models import (
    HospitalEncounter,
    HospitalOrganization,
    HospitalPatient,
    HospitalSyncMeta,
)


@admin.register(HospitalOrganization)
class HospitalOrganizationAdmin(admin.ModelAdmin):
    list_display = (
        "hospital_code",
        "name",
        "hospital_type",
        "province",
        "beds",
        "latitude",
        "longitude",
    )
    list_filter = ("hospital_type", "province")
    search_fields = ("hospital_code", "name")


@admin.register(HospitalPatient)
class HospitalPatientAdmin(admin.ModelAdmin):
    list_display = (
        "patient_id",
        "organization",
        "gender",
        "village_code",
        "insurance_scheme",
        "registered_date",
    )
    list_filter = ("organization", "gender", "insurance_scheme")
    search_fields = ("patient_id", "person_key", "village_code")


@admin.register(HospitalEncounter)
class HospitalEncounterAdmin(admin.ModelAdmin):
    list_display = (
        "encounter_id",
        "organization",
        "encounter_class",
        "start_time",
        "icd10_raw",
        "icd10_code",
        "diagnosis_th",
        "cost_baht",
    )
    list_filter = ("organization", "encounter_class", "icd10_code")
    search_fields = ("encounter_id", "icd10_code", "diagnosis_th")


@admin.register(HospitalSyncMeta)
class HospitalSyncMetaAdmin(admin.ModelAdmin):
    list_display = (
        "province",
        "year",
        "org_count",
        "patient_count",
        "encounter_count",
        "synced_at",
    )
