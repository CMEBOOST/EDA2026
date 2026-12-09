from django.db import models


class HospitalOrganization(models.Model):
    """ข้อมูลโรงพยาบาลจาก FHIR Organization (กรองเฉพาะ จ.อุบลราชธานี)"""

    hospital_code = models.CharField(max_length=5, unique=True)
    province_code = models.CharField(max_length=2, db_index=True)
    name = models.CharField(max_length=255)
    hospital_type = models.CharField(max_length=128)
    province = models.CharField(max_length=64, db_index=True)
    latitude = models.FloatField()
    longitude = models.FloatField()
    beds = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        ordering = ["hospital_code"]

    def __str__(self) -> str:
        return f"[{self.hospital_code}] {self.name} ({self.hospital_type})"


class HospitalPatient(models.Model):
    """ทะเบียนผู้ป่วยราย HN จาก FHIR Patient (1 คนมีได้หลาย HN เชื่อมด้วย person_key)"""

    organization = models.ForeignKey(
        HospitalOrganization,
        on_delete=models.CASCADE,
        related_name="patients",
    )
    patient_id = models.CharField(max_length=64, unique=True)
    hn = models.CharField(max_length=32)
    person_key = models.CharField(max_length=64, db_index=True)
    gender = models.CharField(max_length=16, default="unknown")
    birth_date = models.DateField(null=True, blank=True)
    village_code = models.CharField(max_length=8, null=True, blank=True, db_index=True)
    insurance_scheme = models.CharField(max_length=64, null=True, blank=True, db_index=True)
    registered_date = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["patient_id"]

    def __str__(self) -> str:
        return f"{self.patient_id} (person={self.person_key[:8]}...)"


class HospitalEncounter(models.Model):
    """การมารับบริการจาก FHIR Encounter ปีเป้าหมาย"""

    organization = models.ForeignKey(
        HospitalOrganization,
        on_delete=models.CASCADE,
        related_name="encounters",
    )
    patient = models.ForeignKey(
        HospitalPatient,
        on_delete=models.CASCADE,
        related_name="encounters",
    )
    encounter_id = models.CharField(max_length=64, unique=True)
    encounter_class = models.CharField(max_length=16, db_index=True)
    status = models.CharField(max_length=32)
    start_time = models.DateTimeField(db_index=True)
    icd10_raw = models.CharField(max_length=16, null=True, blank=True)
    icd10_code = models.CharField(max_length=16, null=True, blank=True, db_index=True)
    diagnosis_th = models.CharField(max_length=255, null=True, blank=True)
    cost_baht = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        ordering = ["start_time", "encounter_id"]

    def __str__(self) -> str:
        return f"Encounter/{self.encounter_id} ({self.encounter_class}, {self.icd10_code})"


class HospitalSyncMeta(models.Model):
    """บันทึกประวัติการซิงค์และรายงานคุณภาพข้อมูลโรงพยาบาล"""

    province = models.CharField(max_length=64)
    year = models.PositiveSmallIntegerField()
    org_count = models.PositiveIntegerField(default=0)
    patient_count = models.PositiveIntegerField(default=0)
    encounter_count = models.PositiveIntegerField(default=0)
    quality = models.JSONField(default=dict)
    synced_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["province", "year"],
                name="uniq_hospital_sync_province_year",
            ),
        ]

    def __str__(self) -> str:
        return (
            f"{self.province} / {self.year}: "
            f"{self.org_count} รพ., {self.patient_count} HN, {self.encounter_count} ครั้ง"
        )
