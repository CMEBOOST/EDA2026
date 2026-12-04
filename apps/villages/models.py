from django.db import models


class Village(models.Model):
    village_code = models.CharField(max_length=20, unique=True, db_index=True)
    province = models.CharField(max_length=100, db_index=True)
    name = models.CharField(max_length=255)
    moo = models.PositiveIntegerField()
    subdistrict = models.CharField(max_length=150)
    district = models.CharField(max_length=150)
    latitude = models.FloatField()
    longitude = models.FloatField()
    households = models.PositiveIntegerField()
    population = models.PositiveIntegerField()
    avg_income_per_person = models.FloatField()
    low_income_households = models.PositiveIntegerField()
    reported_date = models.CharField(max_length=30)
    data_year = models.PositiveSmallIntegerField()
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["village_code"]

    def __str__(self) -> str:
        return f"{self.village_code} - {self.name} (หมู่ {self.moo} ต.{self.subdistrict})"


class VillageSyncMeta(models.Model):
    province = models.CharField(max_length=100, unique=True)
    total_raw_villages = models.PositiveIntegerField(default=0)
    kept_villages = models.PositiveIntegerField(default=0)
    year_2568_count = models.PositiveIntegerField(default=0)
    fallback_2567_villages = models.JSONField(default=list, blank=True)
    dropped_villages = models.JSONField(default=list, blank=True)
    synced_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"จปฐ. {self.province} ({self.kept_villages}/{self.total_raw_villages})"
