from django.db import models


class LaborCompany(models.Model):
    company_id = models.PositiveIntegerField(unique=True, db_index=True)
    registration_no = models.CharField(max_length=50, null=True, blank=True)
    company_name_th = models.CharField(max_length=255)
    industry_th = models.CharField(max_length=200, db_index=True)
    tsic_section = models.CharField(max_length=20)
    province_name_th = models.CharField(max_length=100, db_index=True)
    latitude = models.FloatField()
    longitude = models.FloatField()
    employees = models.PositiveIntegerField()
    work_days = models.CharField(max_length=100)
    shifts = models.JSONField(default=list, blank=True)
    founded_date = models.CharField(max_length=30)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["company_id"]

    def __str__(self) -> str:
        return f"[{self.company_id}] {self.company_name_th}"


class LaborWorker(models.Model):
    worker_id = models.PositiveIntegerField(unique=True, db_index=True)
    company = models.ForeignKey(
        LaborCompany,
        on_delete=models.CASCADE,
        related_name="workers",
    )
    person_key = models.CharField(max_length=64, db_index=True)
    sex = models.CharField(max_length=20)
    birth_year = models.PositiveSmallIntegerField()
    education = models.CharField(max_length=100)
    shift_start = models.CharField(max_length=20)
    monthly_salary = models.FloatField(db_index=True)
    commute_mode = models.CharField(max_length=100)
    home_lat = models.FloatField()
    home_lon = models.FloatField()
    home_province = models.CharField(max_length=100)
    sample_weight = models.FloatField()

    class Meta:
        ordering = ["worker_id"]

    def __str__(self) -> str:
        return f"Worker #{self.worker_id} ({self.monthly_salary:,.0f} THB)"


class LaborSyncMeta(models.Model):
    province = models.CharField(max_length=100, unique=True)
    total_companies = models.PositiveIntegerField(default=0)
    total_sampled_workers = models.PositiveIntegerField(default=0)
    synced_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"Labor {self.province} ({self.total_companies} companies, {self.total_sampled_workers} workers)"
