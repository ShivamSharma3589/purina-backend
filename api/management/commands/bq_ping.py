"""`manage.py bq_ping` — check BigQuery credentials and the dataset."""
from __future__ import annotations

from django.core.management.base import BaseCommand

from api.services import bigquery as bq


class Command(BaseCommand):
    help = "Check the BigQuery connection, and optionally run a read query."

    def add_arguments(self, parser):
        parser.add_argument(
            "--sql",
            help="A SELECT to run instead of listing the dataset's tables.",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Only estimate the bytes the query would scan.",
        )

    def handle(self, *args, **options):
        status = bq.ping()
        self.stdout.write(f"config: {status}")
        if not status.get("reachable"):
            return

        sql = options["sql"] or (
            f"SELECT table_name, table_type FROM `{bq.dataset_path()}`"
            ".INFORMATION_SCHEMA.TABLES ORDER BY table_name LIMIT 50"
        )
        if options["dry_run"]:
            self.stdout.write(f"would scan {bq.estimate_bytes(sql):,} bytes")
            return

        rows = bq.query(sql)
        self.stdout.write(f"{len(rows)} row(s)")
        for row in rows[:20]:
            self.stdout.write(f"  {row}")
