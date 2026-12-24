from django.shortcuts import render, redirect, get_object_or_404
from decimal import Decimal, InvalidOperation
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import F
import csv
from io import BytesIO
from django.http import HttpResponse
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from  django.views import View
from django.core.paginator import Paginator
from django.contrib.auth.mixins import LoginRequiredMixin
from accounts.mixins import PharmacyRoleRequiredMixin
from .models import Medicine, StockMovement
from .services import get_low_stock_medicines, restock_medicine, get_expiring_soon_medicines
from datetime import date, timedelta
from django.utils import timezone

class StockListView(PharmacyRoleRequiredMixin, View):
    """Display pharmacy stock, filter low-stock items, and add new medicines."""
    allowed_roles = ['OWNER', 'PHARMACIST']

    def get(self, request):
        pharmacy = request.user.pharmacy
        query = request.GET.get('q', '').strip()
        raw_filter = request.GET.get('filter', '').strip()
        medicines_qs, active_filter, today = _get_filtered_medicines(
            pharmacy, query, raw_filter
        )

        paginator = Paginator(medicines_qs, 15)
        page_obj = paginator.get_page(request.GET.get("page"))

        extra_params = request.GET.copy()
        extra_params.pop("page", None)
        query_string = extra_params.urlencode()

        low_stock_items = get_low_stock_medicines(pharmacy)
        expiring_soon_items = get_expiring_soon_medicines(pharmacy, days=30)

        return render(request, "inventory/stock_list.html", {
            "medicines": page_obj,
            "page_obj": page_obj,
            "query_string": query_string,
            "low_stock_items": low_stock_items,
            "expiring_soon_items": expiring_soon_items,
            "active_filter": active_filter,
            "today": today,
            "query": query,
        })


    @transaction.atomic
    def post(self, request):
        if request.user.role not in ['OWNER', 'PHARMACIST']:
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
        messages.success(request, f"Added {medicine.name} ({medicine.unit}) to inventory.")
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
        movements_qs = StockMovement.objects.filter(
            pharmacy=request.user.pharmacy
        ).select_related('medicine', 'created_by')

        movement_type = request.GET.get("type", "").strip()
        valid_types = {choice[0] for choice in StockMovement.MOVEMENT_CHOICES}
        if movement_type in valid_types:
            movements_qs = movements_qs.filter(movement_type=movement_type)
        else:
            movement_type = ""

        query = request.GET.get("q", "").strip()
        if query:
            movements_qs = movements_qs.filter(medicine__name__icontains=query)

        paginator = Paginator(movements_qs, 25)
        page_obj = paginator.get_page(request.GET.get("page"))

        extra_params = request.GET.copy()
        extra_params.pop("page", None)
        query_string = extra_params.urlencode()

        return render(request, "inventory/movement_list.html", {
            "movements": page_obj,
            "page_obj": page_obj,
            "query_string": query_string,
            "movement_type": movement_type,
            "movement_choices": StockMovement.MOVEMENT_CHOICES,
            "query": query,
        })

class EditMedicineView(PharmacyRoleRequiredMixin, View):
    """Update unit_price, reoder_level, and expiry_date without altering stock_quantity."""
    allowed_roles = ['OWNER', 'PHARMACIST']

    @transaction.atomic
    def post(self, request, medicine_id):
        medicine = get_object_or_404(
            Medicine.objects.select_for_update(),
            id=medicine_id,
            pharmacy=request.user.pharmacy,
            is_active=True,
        )

        raw_price = request.POST.get('unit_price', '').strip()
        raw_order = request.POST.get('reorder_level', '').strip()
        raw_expiry = request.POST.get('expiry_date', '').strip()

        try:
            unit_price = Decimal(raw_price)
            reorder_level = int(raw_order)
        except (InvalidOperation, ValueError):
            messages.error(request, "Enter valid numbers for price and reorder level.")
            return redirect('stock_list')

        if unit_price < 0 or reorder_level < 0:
            messages.error(request, "Price and reorder level cannot be negative.")
            return redirect('stock_list')

        expiry_date = None
        if raw_expiry:
            try:
                expiry_date = date.fromisoformat(raw_expiry)
            except ValueError:
                messages.error(request, "Enter a valid expiry date (YYYY-MM-DD).")
                return redirect('stock_list')

        medicine.unit_price = unit_price
        medicine.reorder_level = reorder_level
        medicine.expiry_date = expiry_date
        medicine.save(update_fields=['unit_price', 'reorder_level', 'expiry_date', 'updated_at'])

        messages.success(request, f"Updated settings for {medicine.name}.")
        if medicine.is_low_stock:
            messages.warning(
                request,
                f"Restock needed: {medicine.name} ({medicine.stock_quantity} left, reorder at {medicine.reorder_level})."
            )
        return redirect('stock_list')


def _get_filtered_medicines(pharmacy, query="", active_filter=""):
    today = timezone.localdate()
    qs = Medicine.objects.filter(pharmacy=pharmacy, is_active=True)

    if query:
        qs = qs.filter(name__icontains=query)

    if active_filter == "low":
        qs = qs.filter(stock_quantity__lte=F("reorder_level"))
    elif active_filter == "expiring":
        qs = qs.filter(
            stock_quantity__gt=0,
            expiry_date__isnull=False,
            expiry_date__lte=today + timedelta(days=30),
        ).order_by("expiry_date", "name")
    else:
        active_filter = ""

    return qs, active_filter, today

def _stock_status_label(med, today):
    labels = ["Restock Needed" if med.is_low_stock else "In Stock"]
    if med.stock_quantity > 0 and med.expiry_date:
        if med.expiry_date < today:
            labels.append("Expired")
        elif med.expiry_date <= today + timedelta(days=30):
            labels.append("Expiring Soon")
    return " / ".join(labels)

class DeleteMedicineView(LoginRequiredMixin, View):
    """Allows Owner to delete a medicine."""
    allowed_roles = ['OWNER']

    def post(self, request, medicine_id):
        medicine = get_object_or_404(
            Medicine, id=medicine_id, pharmacy=request.user.pharmacy, is_active=True
        )
        medicine.is_active = False
        medicine.save(update_fields=['is_active', 'updated_at'])
        messages.success(request, f"Removed {medicine.name} from active stock.")
        return redirect('stock_list')

class StockListCSVView(PharmacyRoleRequiredMixin, View):
    """Download the filtered medicine inventory as CSV."""
    allowed_roles = ["OWNER", "PHARMACIST"]

    def get(self, request):
        pharmacy = request.user.pharmacy
        query = request.GET.get("q", "").strip()
        raw_filter = request.GET.get("filter", "").strip()
        medicines, active_filter, today = _get_filtered_medicines(pharmacy, query, raw_filter)

        suffix = f"-{active_filter}" if active_filter else ""
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = (
            f'attachment; filename="stock{suffix}-{today.isoformat()}.csv"'
        )

        writer = csv.writer(response)
        writer.writerow(["Pharmacy", pharmacy.name])
        writer.writerow(["Export Date", today.isoformat()])
        if active_filter:
            writer.writerow(["Filter", active_filter])
        if query:
            writer.writerow(["Search", query])
        writer.writerow([])

        writer.writerow([
            "Medicine",
            "SKU",
            "Unit",
            "Price (KES)",
            "In Stock",
            "Reorder Level",
            "Expiry Date",
            "Status",
        ])
        for med in medicines:
            writer.writerow([
                med.name,
                med.sku or "",
                med.unit,
                f"{med.unit_price:.2f}",
                med.stock_quantity,
                med.reorder_level,
                med.expiry_date.isoformat() if med.expiry_date else "",
                _stock_status_label(med, today),
            ])

        return response

class StockListPDFView(PharmacyRoleRequiredMixin, View):
    """Download the filtered medicine inventory as a clinical-teal landscape PDF."""
    allowed_roles = ["OWNER", "PHARMACIST"]

    def get(self, request):
        pharmacy = request.user.pharmacy
        query = request.GET.get("q", "").strip()
        raw_filter = request.GET.get("filter", "").strip()
        medicines, active_filter, today = _get_filtered_medicines(pharmacy, query, raw_filter)

        buffer = BytesIO()
        doc = SimpleDocTemplate(
            buffer,
            pagesize=landscape(A4),
            leftMargin=32,
            rightMargin=32,
            topMargin=32,
            bottomMargin=32,
        )
        styles = getSampleStyleSheet()
        teal = colors.HexColor("#0d9488")
        warn_tint = colors.HexColor("#fef3c7")

        subtitle_parts = [f"Export Date: {today.isoformat()}"]
        if active_filter:
            subtitle_parts.append(f"Filter: {active_filter}")
        if query:
            subtitle_parts.append(f"Search: {query}")

        elements = [
            Paragraph(f"{pharmacy.name} — Medicine Inventory", styles["Title"]),
            Paragraph(" | ".join(subtitle_parts), styles["Normal"]),
            Spacer(1, 12),
        ]

        rows = [[
            "Medicine",
            "Unit",
            "Price (KES)",
            "In Stock",
            "Reorder At",
            "Expiry",
            "Status",
        ]]
        low_row_indices = []
        for idx, med in enumerate(medicines, start=1):
            rows.append([
                med.name,
                med.unit,
                f"{med.unit_price:.2f}",
                str(med.stock_quantity),
                str(med.reorder_level),
                med.expiry_date.isoformat() if med.expiry_date else "-",
                _stock_status_label(med, today),
            ])
            if med.is_low_stock:
                low_row_indices.append(idx)

        if len(rows) == 1:
            rows.append(["No medicines matched the current filter.", "-", "-", "-", "-", "-", "-"])

        table = Table(
            rows,
            colWidths=[230, 95, 85, 65, 70, 85, 145],
            repeatRows=1,
        )
        table_style = [
            ("BACKGROUND", (0, 0), (-1, 0), teal),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 8.5),
            ("ALIGN", (2, 0), (4, -1), "RIGHT"),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
            ("PADDING", (0, 0), (-1, -1), 5),
        ]
        for row_idx in low_row_indices:
            table_style.append(("BACKGROUND", (0, row_idx), (-1, row_idx), warn_tint))
        table.setStyle(TableStyle(table_style))
        elements.append(table)

        doc.build(elements)
        buffer.seek(0)

        suffix = f"-{active_filter}" if active_filter else ""
        response = HttpResponse(buffer.getvalue(), content_type="application/pdf")
        response["Content-Disposition"] = (
            f'attachment; filename="stock{suffix}-{today.isoformat()}.pdf"'
        )
        return response