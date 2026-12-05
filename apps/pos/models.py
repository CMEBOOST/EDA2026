from django.db import models


class PosStore(models.Model):
    store_code = models.CharField(max_length=30, unique=True, db_index=True)
    store_name = models.CharField(max_length=255)
    store_type = models.CharField(max_length=50)
    province_code = models.CharField(max_length=10, db_index=True)
    size_sqm = models.FloatField()
    open_date = models.CharField(max_length=30)
    registry_branch_no = models.CharField(max_length=30, null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["store_code"]

    def __str__(self) -> str:
        return f"{self.store_code} - {self.store_name}"


class PosProduct(models.Model):
    sku = models.CharField(max_length=40, unique=True, db_index=True)
    product_name = models.CharField(max_length=255)
    category = models.CharField(max_length=100, db_index=True)
    unit_price = models.FloatField()
    unit_cost = models.FloatField()
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["sku"]

    def __str__(self) -> str:
        return f"{self.sku} - {self.product_name} (฿{self.unit_price:,.2f})"


class PosCustomer(models.Model):
    customer_id = models.CharField(max_length=30, unique=True, db_index=True)
    gender = models.CharField(max_length=10)
    birth_year = models.PositiveSmallIntegerField()
    province_code = models.CharField(max_length=10, db_index=True)
    signup_date = models.CharField(max_length=30)
    member_tier = models.CharField(max_length=40, db_index=True)
    monthly_income = models.FloatField()
    village_code = models.CharField(max_length=20, null=True, blank=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["customer_id"]

    def __str__(self) -> str:
        return f"{self.customer_id} ({self.member_tier}, ฿{self.monthly_income:,.0f}/m)"


class PosTransaction(models.Model):
    txn_id = models.BigIntegerField(unique=True, db_index=True)
    txn_time = models.DateTimeField(db_index=True)
    store_code = models.CharField(max_length=30, db_index=True)
    customer_id = models.CharField(max_length=30, null=True, blank=True, db_index=True)
    channel = models.CharField(max_length=40, db_index=True)
    payment_method = models.CharField(max_length=40, db_index=True)
    basket_size = models.PositiveIntegerField()
    total_amount = models.FloatField()

    class Meta:
        ordering = ["-txn_time", "-txn_id"]

    def __str__(self) -> str:
        return f"TXN #{self.txn_id} ({self.store_code}, ฿{self.total_amount:,.2f})"


class PosSyncMeta(models.Model):
    province_code = models.CharField(max_length=10, default="34")
    year = models.PositiveSmallIntegerField(default=2025)
    store_count = models.PositiveIntegerField(default=0)
    product_count = models.PositiveIntegerField(default=0)
    customer_count = models.PositiveIntegerField(default=0)
    transaction_count = models.PositiveIntegerField(default=0)
    synced_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["province_code", "year"],
                name="unique_pos_sync_province_year",
            )
        ]

    def __str__(self) -> str:
        return f"POS Sync (prov={self.province_code}, year={self.year}, tx={self.transaction_count})"
