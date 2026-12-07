from django.db import models


class TrafficSensor(models.Model):
    sensor_id = models.CharField(max_length=30, unique=True, db_index=True)
    road_name_th = models.CharField(max_length=255)
    road_class = models.CharField(max_length=50)
    direction_th = models.CharField(max_length=100)
    province_name_th = models.CharField(max_length=100, db_index=True)
    lanes = models.PositiveSmallIntegerField()
    sensor_type = models.CharField(max_length=50)
    speed_limit_kmh = models.FloatField(null=True, blank=True)
    installed_date = models.DateField()
    removed_date = models.DateField(null=True, blank=True)
    latitude = models.FloatField()
    longitude = models.FloatField()
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["sensor_id"]

    def __str__(self) -> str:
        return f"{self.sensor_id} {self.road_name_th} ({self.direction_th})"


class TrafficReading(models.Model):
    sensor = models.ForeignKey(
        TrafficSensor,
        on_delete=models.CASCADE,
        related_name="readings",
    )
    period_start = models.DateTimeField(db_index=True)
    period_end = models.DateTimeField()
    car_count = models.IntegerField(null=True, blank=True)
    motorcycle_count = models.IntegerField(null=True, blank=True)
    heavy_vehicle_count = models.IntegerField(null=True, blank=True)
    avg_speed_kmh = models.FloatField(null=True, blank=True)

    class Meta:
        ordering = ["sensor_id", "period_start"]
        constraints = [
            models.UniqueConstraint(
                fields=["sensor", "period_start"],
                name="uniq_traffic_reading_sensor_period_start",
            )
        ]

    def __str__(self) -> str:
        return f"{self.sensor_id} {self.period_start}"


class TrafficSyncMeta(models.Model):
    province = models.CharField(max_length=100, default="อุบลราชธานี")
    year = models.PositiveSmallIntegerField(default=2025)
    sensor_count = models.PositiveIntegerField(default=0)
    reading_count = models.PositiveIntegerField(default=0)
    quality = models.JSONField(default=dict, blank=True)
    synced_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["province", "year"],
                name="uniq_traffic_sync_province_year",
            )
        ]

    def __str__(self) -> str:
        return f"Traffic sync {self.province} {self.year}"
