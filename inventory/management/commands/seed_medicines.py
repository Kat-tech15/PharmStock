from datetime import timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from accounts.models import Pharmacy, User
from inventory.models import Medicine
from inventory.services import restock_medicine

SAMPLE_MEDICINES = [
    ("Paracetamol 500mg", "Pack (20 tabs)", "50.00", 80, 20, 365),
    ("Ibuprofen 400mg", "Pack (20 tabs)", "100.00", 60, 15, 300),
    ("Diclofenac Sodium 50mg", "Pack (10 tabs)", "80.00", 12, 15, 240),
    ("Aspirin 75mg", "Pack (30 tabs)", "120.00", 45, 10, 365),
    ("Paracetamol + Caffeine 500/65mg", "Pack (20 tabs)", "150.00", 50, 15, 280),
    ("Mefenamic Acid 500mg", "Pack (10 tabs)", "140.00", 35, 10, 260),
    ("Naproxen 500mg", "Pack (10 tabs)", "220.00", 30, 10, 290),
    ("Amoxicillin 500mg", "Pack (21 caps)", "250.00", 8, 15, 20),
    ("Amoxicillin + Clavulanic Acid 625mg", "Pack (14 tabs)", "850.00", 25, 10, 210),
    ("Azithromycin 500mg", "Pack (3 tabs)", "350.00", 40, 10, 320),
    ("Ciprofloxacin 500mg", "Pack (10 tabs)", "250.00", 35, 10, 310),
    ("Metronidazole 400mg", "Pack (21 tabs)", "150.00", 50, 15, 270),
    ("Doxycycline 100mg", "Pack (10 caps)", "180.00", 40, 10, 250),
    ("Cephalexin 500mg", "Pack (14 caps)", "420.00", 28, 10, 220),
    ("Cotrimoxazole 480mg", "Pack (20 tabs)", "120.00", 45, 12, 330),
    ("Flucloxacillin 500mg", "Pack (20 caps)", "480.00", 22, 8, 190),
    ("Artemether + Lumefantrine 20/120mg", "Pack (24 tabs)", "200.00", 6, 15, 14),
    ("Albendazole 400mg", "Pack (1 tab)", "60.00", 70, 20, 400),
    ("Mebendazole 100mg", "Pack (6 tabs)", "80.00", 55, 15, 390),
    ("Fluconazole 150mg", "Pack (1 cap)", "150.00", 30, 10, 300),
    ("Clotrimazole 1% Cream", "Tube (20g)", "180.00", 32, 10, 280),
    ("Acyclovir 400mg", "Pack (10 tabs)", "300.00", 20, 8, 240),
    ("Cetirizine 10mg", "Pack (10 tabs)", "80.00", 65, 15, 365),
    ("Loratadine 10mg", "Pack (10 tabs)", "120.00", 50, 12, 350),
    ("Chlorpheniramine 4mg", "Pack (20 tabs)", "50.00", 75, 20, 365),
    ("Salbutamol Inhaler 100mcg", "Inhaler", "450.00", 5, 8, 25),
    ("Cough Syrup (Diphenhydramine/Ammonium)", "Bottle (100ml)", "180.00", 40, 12, 200),
    ("Dextromethorphan Cough Syrup", "Bottle (100ml)", "250.00", 30, 10, 210),
    ("Xylometazoline 0.1% Nasal Spray", "Bottle (10ml)", "320.00", 24, 8, 180),
    ("Omeprazole 20mg", "Pack (14 caps)", "200.00", 55, 15, 340),
    ("Esomeprazole 40mg", "Pack (14 tabs)", "450.00", 28, 10, 290),
    ("Magnesium Trisilicate Chewable", "Pack (20 tabs)", "100.00", 60, 15, 365),
    ("Antacid Oral Suspension", "Bottle (200ml)", "280.00", 26, 8, 220),
    ("Oral Rehydration Salts (ORS)", "Sachet", "30.00", 120, 30, 420),
    ("Zinc Sulfate 20mg", "Pack (10 tabs)", "100.00", 50, 15, 365),
    ("Loperamide 2mg", "Pack (10 caps)", "120.00", 40, 10, 310),
    ("Hyoscine Butylbromide 10mg", "Pack (10 tabs)", "220.00", 34, 10, 270),
    ("Metformin 500mg", "Pack (30 tabs)", "180.00", 50, 15, 365),
    ("Glibenclamide 5mg", "Pack (30 tabs)", "150.00", 35, 10, 320),
    ("Amlodipine 5mg", "Pack (30 tabs)", "250.00", 45, 12, 365),
    ("Losartan 50mg", "Pack (30 tabs)", "350.00", 40, 12, 340),
    ("Hydrochlorothiazide 25mg", "Pack (30 tabs)", "120.00", 42, 12, 365),
    ("Atorvastatin 20mg", "Pack (30 tabs)", "450.00", 30, 10, 310),
    ("Hydrocortisone 1% Cream", "Tube (15g)", "180.00", 28, 8, 240),
    ("Povidone-Iodine 10% Solution", "Bottle (100ml)", "220.00", 25, 8, 300),
    ("Gentamicin 0.3% Eye/Ear Drops", "Bottle (10ml)", "150.00", 30, 10, 180),
    ("Ascorbic Acid (Vitamin C) 500mg", "Pack (30 tabs)", "180.00", 50, 15, 365),
    ("Ferrous Sulfate + Folic Acid", "Pack (30 tabs)", "150.00", 45, 12, 365),
    ("Vitamin B-Complex", "Pack (30 tabs)", "150.00", 48, 12, 365),
    ("Multivitamin Syrup", "Bottle (100ml)", "260.00", 32, 10, 240),
]

class Command(BaseCommand):
    help = "Populate a pharmacy with 50 sample medicines for testing."

    def add_arguments(self, parser):
        parser.add_argument("--pharmacy-id", type=int)
        parser.add_argument("--username", type=str)

    def handle(self, *args, **options):
        pharmacy = (
            Pharmacy.objects.filter(id=options["pharmacy_id"]).first()
            if options["pharmacy_id"]
            else Pharmacy.objects.filter(is_active=True).order_by("id").first()
        )
        if not pharmacy:
            raise CommandError("No active pharmacy found. Onboard a pharmacy first.")

        user = (
            User.objects.filter(username=options["username"]).first()
            if options["username"]
            else User.objects.filter(pharmacy=pharmacy, role="OWNER").order_by("id").first()
            or User.objects.filter(pharmacy=pharmacy).order_by("id").first()
            or User.objects.filter(is_superuser=True).order_by("id").first()
        )
        if not user:
            raise CommandError("No user found to record the initial stock movements.")

        today = timezone.localdate()
        created_count = 0

        for idx, (name, unit, price, qty, reorder, days_to_expiry) in enumerate(SAMPLE_MEDICINES, start=1):
            med, created = Medicine.objects.get_or_create(
                pharmacy=pharmacy,
                name=name,
                unit=unit,
                defaults={
                    "sku": f"MED-{idx:03d}",
                    "unit_price": Decimal(price),
                    "stock_quantity": 0,
                    "reorder_level": reorder,
                    "expiry_date": today + timedelta(days=days_to_expiry),
                },
            )
            if created:
                restock_medicine(
                    pharmacy=pharmacy,
                    medicine_id=med.id,
                    quantity=qty,
                    user=user,
                    note="Initial test seed",
                )
                created_count += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded {created_count} medicines into {pharmacy.name} (recorded by {user.username})."
            )
        )
