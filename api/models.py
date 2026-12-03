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


# ── Signals ───────────────────────────────────────────────────────
class KeywordSignal(models.Model):
    # Unique signal identifier
    signal_id = models.TextField(primary_key=True)
    # Search keyword or query
    keyword = models.TextField()
    # Platform: Google, TikTok, Amazon, Pinterest, Instagram, YouTube, ChatGPT
    platform = models.TextField()
    # Product category e.g. Coffee & Hot Drinks
    category = models.TextField()
    # Search-intent sub-category beneath the category, from the client's taxonomy
    # sub_category = models.TextField(null=True, blank=True)
    # Nestlé brand e.g. Nescafé, KitKat
    brand = models.TextField(null=True, blank=True)
    # Market ISO code e.g. UK, DE, FR
    country = models.TextField()
    # awareness | consideration | purchase
    intent_stage = models.TextField()
    # rising | stable | declining
    momentum = models.TextField()
    # Search volume in current period
    volume_current = models.BigIntegerField(null=True, blank=True)
    # % change vs prior period
    delta_pct = models.FloatField(null=True, blank=True)
    # Related search terms
    related_terms = ArrayField(models.TextField(), null=True, blank=True)
    date = models.DateField(null=True, blank=True)

    class Meta:
        managed = True
        db_table = "keyword_signals"


class KeywordMonthly(models.Model):
    """Monthly search volume facts for a keyword signal"""
    signal = models.ForeignKey(
        KeywordSignal, db_column="signal_id", on_delete=models.CASCADE,
        related_name="monthly",
    )
    month_start = models.DateField()
    volume = models.BigIntegerField(null=True, blank=True)
    is_forecast = models.BooleanField(null=False, blank=False, default=False)

    class Meta:
        managed = True
        db_table = "keyword_monthly"
        unique_together = (("signal", "month_start"),)


class KeywordTag(models.Model):
    signal = models.ForeignKey(
        KeywordSignal, db_column="signal_id", on_delete=models.CASCADE,
        related_name="tags",
    )
    dimension = models.TextField()
    value = models.TextField()

    class Meta:
        managed = True
        db_table = "keyword_tags"
        unique_together = (("signal", "dimension", "value"),)


# ── Taxonomy ──────────────────────────────────────────────────────
class Taxonomy(models.Model):
    node_id = models.TextField(primary_key=True)
    parent = models.ForeignKey(
        "self", db_column="parent_id", null=True, blank=True,
        on_delete=models.CASCADE, related_name="children",
    )
    # Depth in the tree: 0 = Pillar, 1 = Category, 2 = Sub-Category, ...
    level = models.IntegerField()
    # Display name for this node
    label = models.TextField()
    # For level-1 (Category) nodes — matches keyword_signals.category so filters/charts can map straight through
    category_key = models.TextField(null=True, blank=True)    
    # Display order among siblings
    sort_order = models.IntegerField(null=True, blank=True)

    class Meta:
        managed = True
        db_table = "taxonomy"


# ── Dimensions ────────────────────────────────────────────────────
class DimBrand(models.Model):
    """Brand metadata"""
    brand_id = models.TextField(primary_key=True)
    brand_name = models.TextField()
    category = models.TextField()
    parent_brand = models.TextField(null=True, blank=True)
    is_competitor = models.BooleanField(null=True, blank=True)
    color_hex = models.TextField(null=True, blank=True)
    active = models.BooleanField(null=True, blank=True)
    created_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        managed = True
        db_table = "dim_brands"


class DimPlatform(models.Model):
    """Platform metadata"""
    platform_id = models.TextField(primary_key=True)
    platform_name = models.TextField()
    channel_type = models.TextField(null=True, blank=True)
    color_hex = models.TextField(null=True, blank=True)
    active = models.BooleanField(null=True, blank=True)
    created_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        managed = True
        db_table = "dim_platforms"


class DimCountry(models.Model):
    """Country/market metadata with coordinates"""
    country_code = models.TextField(primary_key=True)
    country_name = models.TextField()
    region = models.TextField(null=True, blank=True)
    zone = models.TextField(null=True, blank=True)
    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)
    currency_code = models.TextField(null=True, blank=True)
    active = models.BooleanField(null=True, blank=True)

    class Meta:
        managed = True
        db_table = "dim_countries"


# ── Facts ─────────────────────────────────────────────────────────
class FactSearchVolumeAnnual(models.Model):
    """Annual search volume facts. Volume by Channel chart"""
    id = models.BigAutoField(primary_key=True)
    platform = models.TextField()
    year = models.IntegerField()
    volume_000s = models.FloatField(null=True, blank=True)
    is_forecast = models.BooleanField(null=True, blank=True)
    country = models.TextField(null=True, blank=True)
    category = models.TextField(null=True, blank=True)
    brand = models.TextField(null=True, blank=True)
    data_source = models.TextField(null=True, blank=True)
    updated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        managed = True
        db_table = "fact_search_volume_annual"


class FactBrandShare(models.Model):
    """Brand share facts. Brand vs Competitors charts"""
    id = models.BigAutoField(primary_key=True)
    brand = models.TextField()
    platform = models.TextField()
    channel_type = models.TextField(null=True, blank=True)
    nestle_share_pct = models.FloatField(null=True, blank=True)
    competitor_share_pct = models.FloatField(null=True, blank=True)
    country = models.TextField(null=True, blank=True)
    category = models.TextField(null=True, blank=True)
    period_weeks = models.IntegerField(null=True, blank=True)
    period_end = models.DateField(null=True, blank=True)
    data_source = models.TextField(null=True, blank=True)
    updated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        managed = True
        db_table = "fact_brand_share"


class FactMarketShare(models.Model):
    """Market share facts. Share of Searches donut chart"""
    id = models.BigAutoField(primary_key=True)
    brand = models.TextField()
    share_pct = models.FloatField(null=True, blank=True)
    is_nestle = models.BooleanField(null=True, blank=True)
    country = models.TextField(null=True, blank=True)
    category = models.TextField(null=True, blank=True)
    period_weeks = models.IntegerField(null=True, blank=True)
    period_end = models.DateField(null=True, blank=True)
    data_source = models.TextField(null=True, blank=True)
    updated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        managed = True
        db_table = "fact_market_share"


class FactCountrySignals(models.Model):
    """Country signals facts. Country-level aggregated volumes."""
    country_code = models.TextField(primary_key=True)
    volume_current = models.BigIntegerField(null=True, blank=True)
    delta_pct = models.FloatField(null=True, blank=True)
    signal_count = models.BigIntegerField(null=True, blank=True)
    top_category = models.TextField(null=True, blank=True)
    top_platform = models.TextField(null=True, blank=True)
    brand = models.TextField(null=True, blank=True)
    category = models.TextField(null=True, blank=True)
    period_weeks = models.IntegerField(null=True, blank=True)
    period_end = models.DateField()

    class Meta:
        managed = True
        db_table = "fact_country_signals"
