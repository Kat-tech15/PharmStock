from django.contrib.auth.models import AbstractUser, UserManager as DjangoUserManager
from django.db import models


class UserManager(DjangoUserManager):
    def create_superuser(self, username, email=None, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields["role"] = "SUPER_ADMIN"
        return super().create_superuser(username, email=email, password=password, **extra_fields)


class Pharmacy(models.Model):
    name = models.CharField(max_length=200)
    location = models.CharField(max_length=200, blank=True)
    phone = models.CharField(max_length=30, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


class User(AbstractUser):
    ROLE_CHOICES = [
        ("SUPER_ADMIN", "Super Admin"),
        ("OWNER", "Pharmacy Owner"),
        ("PHARMACIST", "Pharmacist"),
        ("CASHIER", "Cashier"),
    ]

    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default="CASHIER")
    pharmacy = models.ForeignKey(
        Pharmacy,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="staff",
    )

    objects = UserManager()
