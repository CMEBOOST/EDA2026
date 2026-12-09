from django.db import models


class RegistryEstablishment(models.Model):
    """ข้อมูลร้านค้าและสถานประกอบการในทะเบียนพาณิชย์ (กรองเฉพาะ จ.อุบลราชธานี)"""

    source_seq = models.PositiveIntegerField(unique=True)
    registration_no = models.CharField(max_length=13, db_index=True)
    branch_no = models.CharField(max_length=5, blank=True, default="", db_index=True)
    entity_type = models.CharField(max_length=32)
    owner_name = models.CharField(max_length=255, null=True, blank=True)
    store_name = models.CharField(max_length=255)
    tsic_code = models.CharField(max_length=5, db_index=True)
    business_type_th = models.CharField(max_length=255)
    address_th = models.TextField()
    district_th = models.CharField(max_length=128, null=True, blank=True, db_index=True)
    subdistrict_th = models.CharField(max_length=128, null=True, blank=True, db_index=True)
    province = models.CharField(max_length=64, db_index=True)
    latitude = models.FloatField()
    longitude = models.FloatField()
    registered_date = models.DateField()
    status = models.CharField(max_length=64, db_index=True)
    dissolved_date = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["source_seq"]
        constraints = [
            models.UniqueConstraint(
                fields=["registration_no", "branch_no"],
                name="uniq_registry_reg_branch",
            ),
        ]

    def __str__(self) -> str:
        branch_suffix = f" (สาขา {self.branch_no})" if self.branch_no else ""
        return f"[{self.source_seq}] {self.store_name}{branch_suffix} - {self.status}"


class RegistryHoliday(models.Model):
    """ปฏิทินวันหยุดราชการ วันชดเชย วันสำคัญ และแคมเปญช้อปปิ้ง"""

    holiday_date = models.DateField(db_index=True)
    holiday_name = models.CharField(max_length=255)
    holiday_type = models.CharField(max_length=32, db_index=True)

    class Meta:
        ordering = ["holiday_date", "holiday_name"]
        constraints = [
            models.UniqueConstraint(
                fields=["holiday_date", "holiday_name"],
                name="uniq_registry_holiday_date_name",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.holiday_date} — {self.holiday_name} ({self.holiday_type})"


class RegistrySyncMeta(models.Model):
    """บันทึกประวัติการซิงค์และรายงานคุณภาพข้อมูลทะเบียนพาณิชย์และวันหยุด"""

    province = models.CharField(max_length=64)
    holiday_year = models.PositiveSmallIntegerField()
    establishment_count = models.PositiveIntegerField(default=0)
    holiday_count = models.PositiveIntegerField(default=0)
    quality = models.JSONField(default=dict)
    synced_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["province", "holiday_year"],
                name="uniq_registry_sync_province_year",
            ),
        ]

    def __str__(self) -> str:
        return (
            f"{self.province} / {self.holiday_year}: "
            f"{self.establishment_count} กิจการ, {self.holiday_count} วันหยุด"
        )
