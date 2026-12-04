"""Drop the analytics tables: they live in BigQuery now.

Postgres keeps only `authorized_users` (plus Django's own tables). The order
below matters — unique constraints go before the fields they cover, and the
referencing tables before the ones they point at.
"""
from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("api", "0001_initial"),
    ]

    operations = [
        migrations.AlterUniqueTogether(name="keywordmonthly", unique_together=None),
        migrations.AlterUniqueTogether(name="keywordtag", unique_together=None),
        migrations.RemoveField(model_name="keywordmonthly", name="signal"),
        migrations.RemoveField(model_name="keywordtag", name="signal"),
        migrations.RemoveField(model_name="taxonomy", name="parent"),
        migrations.DeleteModel(name="KeywordMonthly"),
        migrations.DeleteModel(name="KeywordTag"),
        migrations.DeleteModel(name="KeywordSignal"),
        migrations.DeleteModel(name="Taxonomy"),
        migrations.DeleteModel(name="DimBrand"),
        migrations.DeleteModel(name="DimCountry"),
        migrations.DeleteModel(name="DimPlatform"),
        migrations.DeleteModel(name="FactBrandShare"),
        migrations.DeleteModel(name="FactCountrySignals"),
        migrations.DeleteModel(name="FactMarketShare"),
        migrations.DeleteModel(name="FactSearchVolumeAnnual"),
    ]
