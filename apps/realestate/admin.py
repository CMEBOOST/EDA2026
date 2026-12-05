from django.contrib import admin

from .models import RealEstateChallengeMeta, RealEstateListing


@admin.register(RealEstateListing)
class RealEstateListingAdmin(admin.ModelAdmin):
    list_display = (
        "listing_id",
        "title",
        "rent_baht",
        "area_sqm",
        "floors",
        "parking_slots",
        "latitude",
        "longitude",
        "updated_at",
    )
    list_filter = ("floors", "parking_slots")
    search_fields = ("listing_id", "title", "address")


@admin.register(RealEstateChallengeMeta)
class RealEstateChallengeMetaAdmin(admin.ModelAdmin):
    list_display = ("key", "total_listings", "synced_at")
