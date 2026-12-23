from django.contrib import admin
from .models import Sale, SaleItem


class SaleItemInline(admin.TabularInline):
    model = SaleItem
    extra = 0
    readonly_fields = ("medicine", "quantity", "unit_price", "line_total")


@admin.register(Sale)
class SaleAdmin(admin.ModelAdmin):
    list_display = ("receipt_number", "pharmacy", "payment_method", "total_amount", "served_by", "created_at")
    list_filter = ("pharmacy", "payment_method")
    search_fields = ("receipt_number",)
    inlines = [SaleItemInline]
