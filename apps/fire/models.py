from django.db import models


class FireStation(models.Model):
    """สถานีดับเพลิงจาก /ws/stations.xml (กรองเฉพาะ จ.อุบลราชธานี)"""

    station_id = models.CharField(max_length=16, unique=True)
    province_code = models.CharField(max_length=2, db_index=True)
    station_name = models.CharField(max_length=255)
    province_name_th = models.CharField(max_length=64, db_index=True)
    latitude = models.FloatField()
    longitude = models.FloatField()
    fire_engines = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["station_id"]

    def __str__(self) -> str:
        return f"[{self.station_id}] {self.station_name} ({self.fire_engines} คัน)"


class FireIncident(models.Model):
    """บันทึกการแจ้งเหตุเพลิงไหม้จาก /ws/incidents.xml (1 แถวต่อการแจ้ง 1 ครั้ง พร้อมคีย์คลัสเตอร์เหตุซ้ำ)"""

    station = models.ForeignKey(
        FireStation,
        on_delete=models.CASCADE,
        related_name="incidents",
    )
    incident_id = models.PositiveIntegerField(unique=True)
    reported_at = models.DateTimeField(db_index=True)
    report_channel = models.CharField(max_length=64)
    latitude = models.FloatField()
    longitude = models.FloatField()
    coords_swapped = models.BooleanField(default=False)
    province_name_th = models.CharField(max_length=64, db_index=True)
    incident_type = models.CharField(max_length=128, db_index=True)
    cause = models.CharField(max_length=128, db_index=True)
    response_minutes = models.FloatField(null=True, blank=True)
    duration_minutes = models.PositiveIntegerField(default=0)
    injuries = models.PositiveIntegerField(default=0)
    deaths = models.PositiveIntegerField(default=0)
    damage_baht = models.PositiveBigIntegerField(default=0)
    cluster_primary_id = models.PositiveIntegerField(db_index=True)
    is_duplicate_report = models.BooleanField(default=False, db_index=True)

    class Meta:
        ordering = ["reported_at", "incident_id"]

    def __str__(self) -> str:
        dup_txt = " [แจ้งซ้ำ]" if self.is_duplicate_report else ""
        return f"#{self.incident_id} {self.incident_type} ({self.reported_at}){dup_txt}"


class FireSyncMeta(models.Model):
    """บันทึกประวัติการซิงค์และรายงานคุณภาพข้อมูลอัคคีภัย"""

    province = models.CharField(max_length=64)
    year = models.PositiveSmallIntegerField()
    fetched_months = models.PositiveSmallIntegerField(default=0)
    station_count = models.PositiveIntegerField(default=0)
    incident_count = models.PositiveIntegerField(default=0)
    unique_event_count = models.PositiveIntegerField(default=0)
    quality = models.JSONField(default=dict)
    synced_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["province", "year"],
                name="uniq_fire_sync_province_year",
            ),
        ]

    def __str__(self) -> str:
        return (
            f"{self.province} / {self.year}: "
            f"{self.station_count} สถานี, {self.unique_event_count} เหตุจริง ({self.incident_count} รายงาน)"
        )
