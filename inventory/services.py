# inventory/services.py
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F
from datetime import timedelta
from django.utils import timezone
from .models import Medicine, StockMovement


@transaction.atomic
def restock_medicine(*, pharmacy, medicine_id, quantity, user, note=""):
    if quantity <= 0:
        raise ValidationError("Restock quantity must be at least 1.")

    medicine = Medicine.objects.select_for_update().get(
        id=medicine_id,
        pharmacy=pharmacy,
        is_active=True,
    )
    medicine.stock_quantity += quantity
    medicine.save(update_fields=["stock_quantity", "updated_at"])

    StockMovement.objects.create(
        pharmacy=pharmacy,
        medicine=medicine,
        movement_type="RESTOCK",
        quantity_change=quantity,
        balance_after=medicine.stock_quantity,
        note=note or "Restock",
        created_by=user,
    )
    return medicine


@transaction.atomic
def deduct_stock_for_sale(*, pharmacy, medicine_id, quantity, user, receipt_number=""):
    if quantity <= 0:
        raise ValidationError("Sale quantity must be at least 1.")

    medicine = Medicine.objects.select_for_update().get(
        id=medicine_id,
        pharmacy=pharmacy,
        is_active=True,
    )
    if medicine.stock_quantity < quantity:
        raise ValidationError(
            f"Not enough stock for {medicine.name} ({medicine.stock_quantity} left)."
        )

    medicine.stock_quantity -= quantity
    medicine.save(update_fields=["stock_quantity", "updated_at"])

    StockMovement.objects.create(
        pharmacy=pharmacy,
        medicine=medicine,
        movement_type="SALE",
        quantity_change=-quantity,
        balance_after=medicine.stock_quantity,
        note=f"Receipt {receipt_number}".strip(),
        created_by=user,
    )
    return medicine

def get_low_stock_medicines(pharmacy):
    return Medicine.objects.filter(
        pharmacy=pharmacy,
        is_active=True,
        stock_quantity__lte=F("reorder_level"),
    ).order_by("stock_quantity", "name")

def get_expiring_soon_medicines(pharmacy, days=30):
    today = timezone.localdate()
    cutoff = today + timedelta(days=days)
    return Medicine.objects.filter(
        pharmacy=pharmacy,
        is_active=True,
        stock_quantity__gt=0,
        expiry_date__isnull=False,
        expiry_date__lte=cutoff,
    ).order_by("expiry_date", "name")