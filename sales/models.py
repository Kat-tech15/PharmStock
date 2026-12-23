from django.conf import settings
from django.db import models


class Sale(models.Model):
    PAYMENT_CHOICES = [
        ("CASH", "Cash"),
        ("MPESA", "M-Pesa"),
        ("CARD", "Card"),
    ]

    pharmacy = models.ForeignKey(
        "accounts.Pharmacy",
        on_delete=models.PROTECT,
        related_name="sales",
    )
    receipt_number = models.CharField(max_length=40)
    payment_method = models.CharField(max_length=20, choices=PAYMENT_CHOICES, default="CASH")
    total_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    served_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["pharmacy", "receipt_number"],
                name="unique_receipt_per_pharmacy",
            )
        ]

    def __str__(self):
        return f"{self.receipt_number} - KES {self.total_amount}"


class SaleItem(models.Model):
    sale = models.ForeignKey(Sale, on_delete=models.CASCADE, related_name="items")
    medicine = models.ForeignKey("inventory.Medicine", on_delete=models.PROTECT)
    quantity = models.PositiveIntegerField()
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    line_total = models.DecimalField(max_digits=12, decimal_places=2)

    def __str__(self):
        return f"{self.medicine.name} x {self.quantity}"
