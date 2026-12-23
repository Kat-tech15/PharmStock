from django.contrib import admin
from .models import Medicine, StockMovement


@admin.register(Medicine)
class MedicineAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "pharmacy",
        "unit",
        "unit_price",
        "stock_quantity",
        "reorder_level",
        "expiry_date",
        "is_active",
    )
    list_filter = ("pharmacy", "is_active", "unit")
    search_fields = ("name", "sku")


@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    list_display = (
        "created_at",
        "pharmacy",
        "medicine",
        "movement_type",
        "quantity_change",
        "balance_after",
        "created_by",
    )
    list_filter = ("pharmacy", "movement_type")
    search_fields = ("medicine__name", "note")
    readonly_fields = (
        "pharmacy",
        "medicine",
        "movement_type",
        "quantity_change",
        "balance_after",
        "note",
        "created_by",
        "created_at",
    )

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
