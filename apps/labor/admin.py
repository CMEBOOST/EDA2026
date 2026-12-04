from django.contrib import admin

from .models import LaborCompany, LaborSyncMeta, LaborWorker


@admin.register(LaborCompany)
class LaborCompanyAdmin(admin.ModelAdmin):
    list_display = (
        "company_id",
        "company_name_th",
        "industry_th",
        "tsic_section",
        "province_name_th",
        "employees",
        "updated_at",
    )
    list_filter = ("province_name_th", "industry_th", "tsic_section")
    search_fields = ("company_id", "company_name_th", "registration_no")


@admin.register(LaborWorker)
class LaborWorkerAdmin(admin.ModelAdmin):
    list_display = (
        "worker_id",
        "company",
        "sex",
        "education",
        "monthly_salary",
        "sample_weight",
        "home_province",
    )
    list_filter = ("sex", "education", "home_province")
    search_fields = ("worker_id", "person_key", "company__company_name_th")


@admin.register(LaborSyncMeta)
class LaborSyncMetaAdmin(admin.ModelAdmin):
    list_display = (
        "province",
        "total_companies",
        "total_sampled_workers",
        "synced_at",
    )
