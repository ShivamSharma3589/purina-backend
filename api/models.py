from __future__ import annotations
from django.contrib.postgres.fields import ArrayField
from django.db import models


# ── Users ─────────────────────────────────────────────────────────
class AuthorizedUser(models.Model):
    ROLE_CHOICES = [("owner", "owner"), ("admin", "admin"), ("viewer", "viewer")]
    email = models.TextField(primary_key=True)
    name = models.TextField(null=True, blank=True)
    role = models.TextField(null=True, blank=True, choices=ROLE_CHOICES)
    markets = ArrayField(models.TextField(), null=True, blank=True)
    brands = ArrayField(models.TextField(), null=True, blank=True)
    identity_provider = models.TextField(null=True, blank=True)
    google_sub = models.TextField(null=True, blank=True, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        managed = True
        db_table = "authorized_users"
