from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin
from .models import Pharmacy, User


@admin.register(Pharmacy)
class PharmacyAdmin(admin.ModelAdmin):
    list_display = ("name", "location", "phone", "is_active", "created_at")
    list_filter = ("is_active",)
    search_fields = ("name", "location")


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    list_display = ("username", "email", "role", "pharmacy", "is_active")
    list_filter = ("role", "pharmacy", "is_active")
    fieldsets = DjangoUserAdmin.fieldsets + (
        ("Pharmacy Access", {"fields": ("role", "pharmacy")}),
    )
    add_fieldsets = DjangoUserAdmin.add_fieldsets + (
        ("Pharmacy Access", {"fields": ("role", "pharmacy")}),
    )
