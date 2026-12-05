from django.db import models


class RealEstateListing(models.Model):
    listing_id = models.CharField(max_length=30, unique=True, db_index=True)
    title = models.CharField(max_length=255)
    rent_baht = models.FloatField()
    area_sqm = models.FloatField()
    floors = models.PositiveSmallIntegerField(null=True, blank=True)
    width_m = models.FloatField(null=True, blank=True)
    parking_slots = models.PositiveSmallIntegerField(default=0)
    parking_text = models.CharField(max_length=50, default="ไม่มี")
    available_from = models.CharField(max_length=50, null=True, blank=True)
    address = models.TextField()
    latitude = models.FloatField()
    longitude = models.FloatField()
    map_url = models.TextField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["listing_id"]

    def __str__(self) -> str:
        return f"{self.listing_id} - {self.title} (฿{self.rent_baht:,.0f})"


class RealEstateChallengeMeta(models.Model):
    key = models.CharField(max_length=50, unique=True, default="default")
    challenge = models.JSONField(default=dict, blank=True)
    total_listings = models.PositiveIntegerField(default=0)
    synced_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"RealEstate Meta ({self.total_listings} listings)"
