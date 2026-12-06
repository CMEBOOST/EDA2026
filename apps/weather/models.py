from django.db import models


class WeatherStation(models.Model):
    station_id = models.CharField(max_length=20, unique=True, db_index=True)
    station_name = models.CharField(max_length=255)
    province_name_th = models.CharField(max_length=100, db_index=True)
    district_th = models.CharField(max_length=100)
    latitude = models.FloatField()
    longitude = models.FloatField()
    elevation_m = models.FloatField(null=True, blank=True)
    opened_date = models.DateField()
    closed_date = models.DateField(null=True, blank=True)
    has_pm25_sensor = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["station_id"]

    def __str__(self) -> str:
        return f"{self.station_id} {self.station_name}"


class WeatherDaily(models.Model):
    station = models.ForeignKey(
        WeatherStation,
        on_delete=models.CASCADE,
        related_name="daily",
    )
    obs_date = models.DateField(db_index=True)
    # None = API ส่ง -999 (วัดไม่ได้) หรือค่าผิดช่วงที่ถูกตัดออก
    temp_max_c = models.FloatField(null=True, blank=True)
    temp_min_c = models.FloatField(null=True, blank=True)
    rainfall_mm = models.FloatField(null=True, blank=True)
    pm25_ugm3 = models.FloatField(null=True, blank=True)

    class Meta:
        ordering = ["station_id", "obs_date"]
        constraints = [
            models.UniqueConstraint(
                fields=["station", "obs_date"],
                name="uniq_weather_daily_station_date",
            )
        ]

    def __str__(self) -> str:
        return f"{self.station_id} {self.obs_date}"


class WeatherSyncMeta(models.Model):
    province = models.CharField(max_length=100, default="อุบลราชธานี")
    year = models.PositiveSmallIntegerField(default=2025)
    station_count = models.PositiveIntegerField(default=0)
    daily_count = models.PositiveIntegerField(default=0)
    quality = models.JSONField(default=dict, blank=True)
    synced_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["province", "year"],
                name="uniq_weather_sync_province_year",
            )
        ]

    def __str__(self) -> str:
        return f"Weather sync {self.province} {self.year}"
