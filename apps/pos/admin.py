from django.contrib import admin

from .models import PosCustomer, PosProduct, PosStore, PosSyncMeta, PosTransaction


@admin.register(PosStore)
class PosStoreAdmin(admin.ModelAdmin):
    list_display = (
        "store_code",
        "store_name",
        "store_type",
        "province_code",
        "size_sqm",
        "open_date",
        "registry_branch_no",
    )
    list_filter = ("province_code", "store_type")
    search_fields = ("store_code", "store_name", "registry_branch_no")


@admin.register(PosProduct)
class PosProductAdmin(admin.ModelAdmin):
    list_display = ("sku", "product_name", "category", "unit_price", "unit_cost")
    list_filter = ("category",)
    search_fields = ("sku", "product_name")


@admin.register(PosCustomer)
class PosCustomerAdmin(admin.ModelAdmin):
    list_display = (
        "customer_id",
        "gender",
        "birth_year",
        "member_tier",
        "monthly_income",
        "village_code",
        "province_code",
    )
    list_filter = ("province_code", "member_tier", "gender")
    search_fields = ("customer_id", "village_code")


@admin.register(PosTransaction)
class PosTransactionAdmin(admin.ModelAdmin):
    list_display = (
        "txn_id",
        "txn_time",
        "store_code",
        "customer_id",
        "channel",
        "payment_method",
        "basket_size",
        "total_amount",
    )
    list_filter = ("store_code", "channel", "payment_method")
    search_fields = ("txn_id", "customer_id", "store_code")


@admin.register(PosSyncMeta)
class PosSyncMetaAdmin(admin.ModelAdmin):
    list_display = (
        "province_code",
        "year",
        "store_count",
        "product_count",
        "customer_count",
        "transaction_count",
        "synced_at",
    )
