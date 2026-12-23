from django.conf import settings
from django.db import models


class Medicine(models.Model):
    pharmacy = models.ForeignKey(
        "accounts.Pharmacy",
        on_delete=models.PROTECT,
        related_name="medicines",
    )
    name = models.CharField(max_length=200)
    sku = models.CharField(max_length=60, blank=True)
    unit = models.CharField(max_length=40, default="Pack")
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    stock_quantity = models.PositiveIntegerField(default=0)
    reorder_level = models.PositiveIntegerField(default=10)
    expiry_date = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["pharmacy", "name", "unit"],
                name="unique_medicine_per_pharmacy",
            )
        ]

    @property
    def is_low_stock(self):
        return self.stock_quantity <= self.reorder_level

    def __str__(self):
        return f"{self.name} ({self.unit})"


class StockMovement(models.Model):
    MOVEMENT_CHOICES = [
        ("RESTOCK", "Restock"),
        ("SALE", "Sale Deduction"),
        ("ADJUSTMENT", "Manual Adjustment"),
    ]

    pharmacy = models.ForeignKey(
        "accounts.Pharmacy",
        on_delete=models.PROTECT,
        related_name="stock_movements",
    )
    medicine = models.ForeignKey(
        Medicine,
        on_delete=models.PROTECT,
        related_name="movements",
    )
    movement_type = models.CharField(max_length=20, choices=MOVEMENT_CHOICES)
    quantity_change = models.IntegerField()
    balance_after = models.PositiveIntegerField()
    note = models.CharField(max_length=255, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.medicine.name}: {self.quantity_change:+d} ({self.movement_type})"
