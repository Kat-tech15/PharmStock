from django.shortcuts import render, redirect, get_object_or_404
from decimal import Decimal
import uuid
import csv
from io import BytesIO
from django.http import HttpResponse
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.views import View
from django.core.exceptions import ValidationError
from accounts.mixins import PharmacyRoleRequiredMixin
from django.utils import timezone
from inventory.models import Medicine
from inventory.services import deduct_stock_for_sale, get_low_stock_medicines
from .models import Sale, SaleItem
from datetime import date, datetime, time, timedelta
from django.db.models import Count, Sum

def _generate_receipt_number():
    stamp = timezone.localtime().strftime("%Y%m%d%H%M%S")
    suffix = str(uuid.uuid4().hex)[:4].upper()
    return f"RCPT-{stamp}-{suffix}"


class RecordSaleView(PharmacyRoleRequiredMixin, View):
    """Record a multi-item sale, build receipt items, and deduct stock accordingly."""
    allowed_roles = ["OWNER", "PHARMACIST"]

    def get(self, request):
        medicines = Medicine.objects.filter(
            pharmacy=request.user.pharmacy,
            is_active=True,
            stock_quantity__gt=0,
        ).order_by("name")
        return render(request, "sales/record_sale.html", {
            "medicines": medicines,
            "payment_choices": Sale.PAYMENT_CHOICES,
        })

    @transaction.atomic
    def post(self, request):
        pharmacy = request.user.pharmacy
        med_ids = request.POST.getlist("medicine_id[]")
        quantities = request.POST.getlist("quantity[]")
        payment_method = request.POST.get("payment_method", "CASH").strip()

        valid_methods = {choice[0] for choice in Sale.PAYMENT_CHOICES}
        if payment_method not in valid_methods:
            payment_method = "CASH"

        # Merge duplicate medicine rows submitted on the same receipt
        requested_lines = {}
        for i in range(len(med_ids)):
            raw_med_id = (med_ids[i] if i < len(med_ids) else "").strip()
            if not raw_med_id:
                continue

            try:
                med_id = int(raw_med_id)
                qty = int((quantities[i] if i < len(quantities) else "0") or 0)
            except ValueError:
                messages.error(request, "Select a valid medicine and enter a quantity of at least 1.")
                return redirect("record_sale")

            if qty <= 0:
                messages.error(request, "Every selected medicine must have a quantity of at least 1.")
                return redirect("record_sale")

            requested_lines[med_id] = requested_lines.get(med_id, 0) + qty

        if not requested_lines:
            messages.error(request, "Select at least one medicine before completing the sale.")
            return redirect("record_sale")

        receipt_number = _generate_receipt_number()
        sale = Sale.objects.create(
            pharmacy=pharmacy,
            receipt_number=receipt_number,
            payment_method=payment_method,
            served_by=request.user,
        )

        total_amount = Decimal("0.00")
        low_stock_alerts = []

        for med_id, qty in requested_lines.items():
            try:
                updated_med = deduct_stock_for_sale(
                    pharmacy=pharmacy,
                    medicine_id=med_id,
                    quantity=qty,
                    user=request.user,
                    receipt_number=receipt_number,
                )
            except Medicine.DoesNotExist:
                transaction.set_rollback(True)
                messages.error(request, "One of the selected medicines was not found.")
                return redirect("record_sale")
            except ValidationError as exc:
                transaction.set_rollback(True)
                messages.error(request, exc.message)
                return redirect("record_sale")

            line_total = updated_med.unit_price * qty
            SaleItem.objects.create(
                sale=sale,
                medicine=updated_med,
                quantity=qty,
                unit_price=updated_med.unit_price,
                line_total=line_total,
            )
            total_amount += line_total

            if updated_med.is_low_stock:
                low_stock_alerts.append(
                    f"{updated_med.name} ({updated_med.stock_quantity} left)"
                )

        sale.total_amount = total_amount
        sale.save(update_fields=["total_amount"])

        messages.success(
            request,
            f"Sale {sale.receipt_number} saved (KES {sale.total_amount}). Stock deducted.",
        )
        if low_stock_alerts:
            messages.warning(request, "Restock needed: " + ", ".join(low_stock_alerts))
        return redirect("sale_detail", sale_id=sale.id)

class SaleListView(PharmacyRoleRequiredMixin, View):
    """List completed receipts for the current pharmacy."""
    allowed_roles = ['OWNER', 'PHARMACIST']

    def get(self, request):
        sales_qs = Sale.objects.filter(
            pharmacy=request.user.pharmacy
        ).select_related("served_by")

        payment_method = request.GET.get("payment", "").strip()
        valid_methods = {choice[0] for choice in Sale.PAYMENT_CHOICES}
        if payment_method in valid_methods:
            sales_qs = sales_qs.filter(payment_method=payment_method)
        else:
            payment_method = ""

        query = request.GET.get("q", "").strip()
        if query:
            sales_qs = sales_qs.filter(receipt_number__icontains=query)

        paginator = Paginator(sales_qs, 20)
        page_obj = paginator.get_page(request.GET.get("page"))

        extra_params = request.GET.copy()
        extra_params.pop("page", None)
        query_string = extra_params.urlencode()

        return render(request, 'sales/sale_list.html', {
            'sales': page_obj,
            "page_obj": page_obj,
            "query_string": query_string,
            "payment_method": payment_method,
            "payment_choices": Sale.PAYMENT_CHOICES,
            "query": query,
            })

class SaleDetailView(PharmacyRoleRequiredMixin, View):
    """Show itemized receipt details for a completed sale."""
    allowed_roles = ['OWNER', 'PHARMACIST']

    def get(self, request, sale_id):
        sale = get_object_or_404(
            Sale.objects.select_related('pharmacy', 'served_by'),
            id=sale_id,
            pharmacy=request.user.pharmacy,
        )
        items = sale.items.select_related('medicine').all()

        return render(request, 'sales/sale_detail.html', {
            'sale': sale,
            'items': items,
        })

class DailySummaryView(PharmacyRoleRequiredMixin, View):
    """Owner summary of daily sales by payment method (KES) and low-stock medicines."""
    allowed_roles = ['OWNER']

    def get(self, request):
        pharmacy = request.user.pharmacy
        raw_date = request.GET.get('date', '').strip()

        try:
            selected_date = date.fromisoformat(raw_date) if raw_date else timezone.localdate()
        except ValueError:
            selected_date = timezone.localdate()

        tz = timezone.get_current_timezone()
        day_start = timezone.make_aware(datetime.combine(selected_date, time.min), tz)
        day_end = day_start + timedelta(days=1)

        day_sales = Sale.objects.filter(
            pharmacy=pharmacy,
            created_at__gte=day_start,
            created_at__lt=day_end,
        )

        totals = day_sales.aggregate(
            grand_total=Sum('total_amount', default=Decimal('0.00')),
            receipt_count=Count('id')
        )

        method_totals = {
            "CASH": Decimal("0.00"),
            "MPESA": Decimal("0.00"),
        }
        method_counts = {
            "CASH": 0,
            "MPESA": 0,
        }

        grouped = day_sales.values("payment_method").annotate(
            total=Sum("total_amount", default=Decimal("0.00")),
            count=Count("id"),
        )
        for row in grouped:
            method = row["payment_method"]
            if method in method_totals:
                method_totals[method] = row["total"]
                method_counts[method] = row["count"]

        top_items = (
            SaleItem.objects.filter(sale__in=day_sales)
            .values("medicine__name", "medicine__unit")
            .annotate(
                units_sold=Sum("quantity"),
                revenue=Sum('line_total', default=Decimal("0.00")),
            )
            .order_by("-revenue", "medicine__name")[:15]
        )

        low_stock_items = get_low_stock_medicines(pharmacy)

        return render(request, 'sales/daily_summary.html', {
            'selected_date': selected_date,
            'grand_total': totals['grand_total'],
            'receipt_count': totals['receipt_count'],
            'cash_total': method_totals['CASH'],
            'cash_count': method_counts['CASH'],
            'mpesa_total': method_totals['MPESA'],
            'mpesa_counts': method_counts['MPESA'],
            'top_items': top_items,
            'low_stock_items': low_stock_items,
        })


def _build_daily_summary_context(pharmacy, raw_date):
    try:
        selected_date = date.fromisoformat(raw_date) if raw_date else timezone.localdate()
    except ValueError:
        selected_date = timezone.localdate()

    tz = timezone.get_current_timezone()
    day_start = timezone.make_aware(datetime.combine(selected_date, time.min), tz)
    day_end = day_start + timedelta(days=1)

    day_sales = Sale.objects.filter(
        pharmacy=pharmacy,
        created_at__gte=day_start,
        created_at__lt=day_end,
    )

    totals = day_sales.aggregate(
        grand_total=Sum("total_amount", default=Decimal("0.00")),
        receipt_count=Count("id"),
    )

    method_totals = {
        "CASH": Decimal("0.00"),
        "MPESA": Decimal("0.00"),
        "CARD": Decimal("0.00"),
    }
    method_counts = {
        "CASH": 0,
        "MPESA": 0,
        "CARD": 0,
    }

    grouped = day_sales.values("payment_method").annotate(
        total=Sum("total_amount", default=Decimal("0.00")),
        count=Count("id"),
    )
    for row in grouped:
        method = row["payment_method"]
        if method in method_totals:
            method_totals[method] = row["total"]
            method_counts[method] = row["count"]

    top_items = (
        SaleItem.objects.filter(sale__in=day_sales)
        .values("medicine__name", "medicine__unit")
        .annotate(
            units_sold=Sum("quantity"),
            revenue=Sum("line_total", default=Decimal("0.00")),
        )
        .order_by("-revenue", "medicine__name")
    )

    low_stock_items = get_low_stock_medicines(pharmacy)

    return {
        "selected_date": selected_date,
        "grand_total": totals["grand_total"],
        "receipt_count": totals["receipt_count"],
        "cash_total": method_totals["CASH"],
        "cash_count": method_counts["CASH"],
        "mpesa_total": method_totals["MPESA"],
        "mpesa_count": method_counts["MPESA"],
        "card_total": method_totals["CARD"],
        "card_count": method_counts["CARD"],
        "top_items": top_items,
        "low_stock_items": low_stock_items,
    }

class DailySummaryView(PharmacyRoleRequiredMixin, View):
    """Owner summary of daily sales by payment method (KES) and low-stock medicines."""
    allowed_roles = ["OWNER"]

    def get(self, request):
        raw_date = request.GET.get("date", "").strip()
        ctx = _build_daily_summary_context(request.user.pharmacy, raw_date)
        return render(request, "sales/daily_summary.html", ctx)

class DailySummaryCSVView(PharmacyRoleRequiredMixin, View):
    """Download the daily sales and low-stock summary as CSV."""
    allowed_roles = ["OWNER"]

    def get(self, request):
        pharmacy = request.user.pharmacy
        raw_date = request.GET.get("date", "").strip()
        ctx = _build_daily_summary_context(pharmacy, raw_date)
        date_str = ctx["selected_date"].isoformat()

        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="daily-summary-{date_str}.csv"'

        writer = csv.writer(response)
        writer.writerow(["Pharmacy", pharmacy.name])
        writer.writerow(["Report Date", date_str])
        writer.writerow([])

        writer.writerow(["Payment Method", "Receipts", "Total (KES)"])
        writer.writerow(["Cash", ctx["cash_count"], f"{ctx['cash_total']:.2f}"])
        writer.writerow(["M-Pesa", ctx["mpesa_count"], f"{ctx['mpesa_total']:.2f}"])
        writer.writerow(["Card", ctx["card_count"], f"{ctx['card_total']:.2f}"])
        writer.writerow(["Grand Total", ctx["receipt_count"], f"{ctx['grand_total']:.2f}"])
        writer.writerow([])

        writer.writerow(["Medicines Sold", "Unit", "Qty Sold", "Revenue (KES)"])
        for row in ctx["top_items"]:
            writer.writerow([
                row["medicine__name"],
                row["medicine__unit"],
                row["units_sold"],
                f"{row['revenue']:.2f}",
            ])
        writer.writerow([])

        writer.writerow(["Low-Stock Medicine", "Unit", "In Stock", "Reorder Level"])
        for med in ctx["low_stock_items"]:
            writer.writerow([med.name, med.unit, med.stock_quantity, med.reorder_level])

        return response

class DailySummaryPDFView(PharmacyRoleRequiredMixin, View):
    """Download the daily sales and low-stock summary as a clinical-teal PDF report."""
    allowed_roles = ["OWNER"]

    def get(self, request):
        pharmacy = request.user.pharmacy
        raw_date = request.GET.get("date", "").strip()
        ctx = _build_daily_summary_context(pharmacy, raw_date)
        date_str = ctx["selected_date"].isoformat()

        buffer = BytesIO()
        doc = SimpleDocTemplate(
            buffer,
            pagesize=A4,
            leftMargin=36,
            rightMargin=36,
            topMargin=36,
            bottomMargin=36,
        )
        styles = getSampleStyleSheet()
        teal = colors.HexColor("#0d9488")
        soft_tint = colors.HexColor("#f0fdfa")
        warn_tint = colors.HexColor("#fef3c7")

        elements = [
            Paragraph(f"{pharmacy.name} — Daily Summary", styles["Title"]),
            Paragraph(f"Report Date: {date_str}", styles["Normal"]),
            Spacer(1, 12),
        ]

        payment_data = [
            ["Payment Method", "Receipts", "Total (KES)"],
            ["Cash", str(ctx["cash_count"]), f"{ctx['cash_total']:.2f}"],
            ["M-Pesa", str(ctx["mpesa_count"]), f"{ctx['mpesa_total']:.2f}"],
            ["Card", str(ctx["card_count"]), f"{ctx['card_total']:.2f}"],
            ["Grand Total", str(ctx["receipt_count"]), f"{ctx['grand_total']:.2f}"],
        ]
        payment_table = Table(payment_data, colWidths=[220, 120, 180])
        payment_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), teal),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
            ("BACKGROUND", (0, -1), (-1, -1), soft_tint),
            ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
            ("PADDING", (0, 0), (-1, -1), 6),
        ]))
        elements.extend([payment_table, Spacer(1, 16)])

        elements.append(Paragraph("Medicines Sold", styles["Heading2"]))
        sold_rows = [["Medicine", "Unit", "Qty Sold", "Revenue (KES)"]]
        for row in ctx["top_items"]:
            sold_rows.append([
                row["medicine__name"],
                row["medicine__unit"],
                str(row["units_sold"]),
                f"{row['revenue']:.2f}",
            ])
        if len(sold_rows) == 1:
            sold_rows.append(["No sales recorded on this date.", "-", "-", "0.00"])

        sold_table = Table(sold_rows, colWidths=[230, 110, 70, 110])
        sold_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), teal),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("ALIGN", (2, 0), (-1, -1), "RIGHT"),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
            ("PADDING", (0, 0), (-1, -1), 5),
        ]))
        elements.extend([sold_table, Spacer(1, 16)])

        elements.append(Paragraph("Low-Stock Medicines", styles["Heading2"]))
        low_rows = [["Medicine", "Unit", "In Stock", "Reorder At"]]
        for med in ctx["low_stock_items"]:
            low_rows.append([
                med.name,
                med.unit,
                str(med.stock_quantity),
                str(med.reorder_level),
            ])
        if len(low_rows) == 1:
            low_rows.append(["All active medicines are above reorder level.", "-", "-", "-"])

        low_table = Table(low_rows, colWidths=[230, 110, 90, 90])
        low_style = [
            ("BACKGROUND", (0, 0), (-1, 0), teal),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("ALIGN", (2, 0), (-1, -1), "RIGHT"),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
            ("PADDING", (0, 0), (-1, -1), 5),
        ]
        if ctx["low_stock_items"]:
            low_style.append(("BACKGROUND", (0, 1), (-1, -1), warn_tint))
        low_table.setStyle(TableStyle(low_style))
        elements.append(low_table)

        doc.build(elements)
        buffer.seek(0)

        response = HttpResponse(buffer.getvalue(), content_type="application/pdf")
        response["Content-Disposition"] = f'attachment; filename="daily-summary-{date_str}.pdf"'
        return response