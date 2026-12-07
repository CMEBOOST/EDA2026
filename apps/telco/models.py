from django.db import models


class TelcoTower(models.Model):
    tower_id = models.CharField(max_length=30, unique=True, db_index=True)
    province_code = models.CharField(max_length=10, db_index=True)
    operator = models.CharField(max_length=100)
    technology = models.CharField(max_length=30)
    latitude = models.FloatField()
    longitude = models.FloatField()
    installed_date = models.DateField()
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["tower_id"]

    def __str__(self) -> str:
        return f"{self.tower_id} ({self.operator} · {self.technology})"


class TelcoFootfall(models.Model):
    tower = models.ForeignKey(
        TelcoTower,
        on_delete=models.CASCADE,
        related_name="footfalls",
    )
    hour_start = models.DateTimeField(db_index=True)
    # None = ถูกปิดบังตามเกณฑ์ความเป็นส่วนตัว (ค่าน้อยกว่าเกณฑ์) หรือค่าผิดช่วง
    active_users = models.IntegerField(null=True, blank=True)

    class Meta:
        ordering = ["tower_id", "hour_start"]
        constraints = [
            models.UniqueConstraint(
                fields=["tower", "hour_start"],
                name="uniq_telco_footfall_tower_hour_start",
            )
        ]

    def __str__(self) -> str:
        return f"{self.tower_id} {self.hour_start}"


class TelcoSyncMeta(models.Model):
    province_code = models.CharField(max_length=10, default="34")
    year = models.PositiveSmallIntegerField(default=2025)
    tower_count = models.PositiveIntegerField(default=0)
    reading_count = models.PositiveIntegerField(default=0)
    fetched_files = models.PositiveIntegerField(default=0)
    quality = models.JSONField(default=dict, blank=True)
    synced_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["province_code", "year"],
                name="uniq_telco_sync_province_year",
            )
        ]

    def __str__(self) -> str:
        return f"Telco sync {self.province_code} {self.year}"
