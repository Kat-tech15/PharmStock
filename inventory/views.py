from django.shortcuts import render, redirect
from decimal import Decimal, InvalidOperation
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import F
from  django.views import View
from accounts.mixins import PharmacyRoleRequiredMixin
from .models import Medicine, StockMovement
from .services import get_low_stock_medicines, restock_medicine

class StockListView(PharmacyRoleRequiredMixin, View):
    """Display pharmacy stock, filter low-stock items, and add new medicines."""
    allowed_roles = ['OWNER', 'PHARMACIST']

    def get(self, request):
        pharmacy = request.user.pharmacy
        medicines = Medicine.objects.filter(pharmacy=pharmacy, is_active=True)

        query = request.GET.get('q', '').strip()
        if query:
            medicines = medicines.filter(name__icontains=query)


        if request.GET.get('filter') == 'low':
            medicines = medicines.filter(stock_quantity__lte=F('reorder_level'))

        low_stock_items = get_low_stock_medicines(pharmacy)

        return render(request, "inventory/stock_list.html", {
            "medicines": medicines,
            "low_stock_items": low_stock_items,
            "query": query,
        })

    @transaction.atomic
    def post(self, request):
        if request.role not in ['OWNER', 'PHARMACIST']:
            messages.error(request, "You do not have permission to add new medicines.")
            return redirect('stock_list')

        name = request.POST.get('name', '').strip()
        sku = request.POST.get('sku', '').strip()
        unit = request.POST.get('unit', 'Pack').strip() or 'Pack'
        expiry_date = request.POST.get('expiry_date', '') or None

        if not name:
            messages.error(request, "Medicine name is required.")
            return redirect('stock_list')

        try:
            unit_price = Decimal(request.POST.get('unit_price') or '0')
            opening_stock = int(request.POST.get('opening_stock') or '0')
            reorder_level = int(request.POST.get('reorder_level') or '10')
        except (InvalidOperation, ValueError):
            messages.error(request, "Enter valid numbers for price, stock, and reorder level.")
            return redirect('stock_list')

        if unit_price < 0 or opening_stock < 0 or reorder_level < 0:
            messages.error(request, "Price and quantities cannot be negative.")
            return redirect('stock_list')

        try:
            medicine = Medicine.objects.create(
                pharmacy=request.user.pharmacy,
                name=name,
                sku=sku,
                unit=unit,
                unit_price=unit_price,
                stock_quantity=0,
                reorder_level=reorder_level,
                expiry_date=expiry_date
            )
        except IntegrityError:
            messages.error(request, f"Medicine with name '{name}' already exists.")
            return redirect('stock_list')
        
        if opening_stock > 0:
            restock_medicine(
                pharmacy=request.user.pharmacy,
                medicine_id=medicine.id,
                quantity=opening_stock,
                user=request.user,
                note="Opening stock",
            )
        messages.success(request, f"Added {medicine.name} ({medicine.unit} to inventory.)")
        return redirect('stock_list')


class RestockMedicineView(PharmacyRoleRequiredMixin, View):
    """Add stock to an existing medicine via restock_medicine()."""
    allowed_roles = ['OWNER', 'PHARMACIST']

    @transaction.atomic
    def post(self, request, medicine_id):
        try:
            qty = int(request.POST.get('quantity') or 0)
        except ValueError:
            qty = 0
        
        note = request.POST.get('note', '').strip() 

        try:
            updated = restock_medicine(
                pharmacy=request.user.pharmacy,
                medicine_id=medicine_id,
                quantity=qty,
                user=request.user,
                note=note,
            )
            messages.success(
                request,
                f"Restocked {updated.name}. New stock: {updated.stock_quantity}.",
            )
        except ValidationError as exc:
            messages.error(request, exc.message)

        return redirect('stock_list')

class StockMovementListView(PharmacyRoleRequiredMixin, View):
    """Audit ledger of restocks, sales deductions, and adjustments."""
    allowed_roles = ['OWNER', 'PHARMACIST']

    def get(self, request):
        movements = StockMovement.objects.filter(
            pharmacy=request.user.pharmacy
        ).select_related('medicine', 'created_by')[:150]

        return render(request, "inventory/movement_list.html", {
            "movements": movements,
        })