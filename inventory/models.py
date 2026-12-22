from django.db import models
from django.conf import settings
from django.db.models import F


class Medicine(models.Model):
    pharmacy = models.Forei