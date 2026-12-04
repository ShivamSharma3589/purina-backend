"""Read-only BigQuery access"""
from __future__ import annotations

import logging
import os
import re
import threading
from datetime import date, datetime
from typing import Any

from django.conf import settings
from google.cloud import bigquery

logger = logging.getLogger(__name__)

_client: Any = None
_client_lock = threading.Lock()

_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_LEADING_COMMENTS = re.compile(r"^(--[^\n]*\n|/\*.*?\*/|\s)+", re.S)
_READ_START = re.compile(r"^(select|with)\b", re.I)
_FORBIDDEN = re.compile(
    r"\b(insert|update|delete|merge|truncate|drop|create|alter|grant|revoke)\b",
    re.I,
)

_DML_START = re.compile(r"^(merge|insert|update|delete)", re.I)

_NOT_CONFIGURED = "BIGQUERY_PROJECT_ID and BIGQUERY_DATASET must be set"


class BigQueryUnavailable(RuntimeError):
    """Not configured, or the client could not be built."""


def _cfg() -> dict:
    return settings.CIM_SETTINGS


def is_configured() -> bool:
    return bool(_cfg()["bigquery_project_id"] and _cfg()["bigquery_dataset"])


def dataset_path() -> str:
    """`project.dataset`, unquoted."""
    return f"{_cfg()['bigquery_project_id']}.{_cfg()['bigquery_dataset']}"


def table(name: str) -> str:
    """Backticked `project.dataset.name`. Bare names work too — see _job_config."""
    if not _IDENTIFIER.match(name):
        raise ValueError(f"Not a valid BigQuery table name: {name!r}")
    if not is_configured():
        raise BigQueryUnavailable(_NOT_CONFIGURED)
    return f"`{dataset_path()}.{name}`"


def get_client():
    """The process-wide client, built on first use."""
    global _client
    if _client is not None:
        return _client
    if not is_configured():
        raise BigQueryUnavailable(_NOT_CONFIGURED)

    # Credentials: this key file, or the ambient service account on GCP.
    key_path = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS")
    if key_path and not os.path.isfile(key_path):
        raise BigQueryUnavailable(
            f"GOOGLE_APPLICATION_CREDENTIALS points at a missing file: {key_path}"
        )

    with _client_lock:
        if _client is None:
            try:
                _client = bigquery.Client(
                    project=_cfg()["bigquery_project_id"],
                    location=_cfg()["bigquery_location"] or None,
                )
            except Exception as exc:  # noqa: BLE001
                logger.exception("Could not create the BigQuery client")
                raise BigQueryUnavailable(str(exc)) from exc
    return _client


def reset_client() -> None:
    """Drop the cached client — for tests, or after changing credentials."""
    global _client
    with _client_lock:
        _client = None


def _assert_read_only(sql: str) -> None:
    body = _LEADING_COMMENTS.sub("", sql, count=1).lstrip()
    if not _READ_START.match(body):
        raise ValueError("Only SELECT (or WITH … SELECT) queries are allowed")
    if _FORBIDDEN.search(body):
        raise ValueError("Write and DDL statements are not allowed against BigQuery")
    if ";" in body.rstrip().rstrip(";"):
        raise ValueError("Only one statement per query")


def _bq_type(value: Any) -> str:
    # bool before int, datetime before date: each is a subclass of the next.
    if isinstance(value, bool):
        return "BOOL"
    if isinstance(value, int):
        return "INT64"
    if isinstance(value, float):
        return "FLOAT64"
    if isinstance(value, datetime):
        return "TIMESTAMP"
    if isinstance(value, date):
        return "DATE"
    return "STRING"


def _query_parameters(params: dict[str, Any]):
    out = []
    for name, value in params.items():
        if isinstance(value, (list, tuple, set, frozenset)):
            values = list(value)
            element = _bq_type(values[0]) if values else "STRING"
            out.append(bigquery.ArrayQueryParameter(name, element, values))
        else:
            out.append(bigquery.ScalarQueryParameter(name, _bq_type(value), value))
    return out


def _job_config(params: dict[str, Any] | None, *, dry_run: bool, max_bytes: int | None):
    cfg = _cfg()
    return bigquery.QueryJobConfig(
        query_parameters=_query_parameters(params or {}),
        default_dataset=bigquery.DatasetReference(
            cfg["bigquery_project_id"], cfg["bigquery_dataset"]
        ),
        # BigQuery bills per byte scanned; this caps one query's damage.
        maximum_bytes_billed=max_bytes or cfg["bigquery_max_bytes_billed"],
        use_query_cache=True,
        dry_run=dry_run,
    )


def query(
    sql: str,
    params: dict[str, Any] | None = None,
    *,
    timeout: float | None = None,
    max_bytes: int | None = None,
) -> list[dict[str, Any]]:
    """Run a read query, rows as dicts. Values go as `@name` params, never inlined."""
    _assert_read_only(sql)
    client = get_client()
    job = client.query(
        sql, job_config=_job_config(params, dry_run=False, max_bytes=max_bytes)
    )
    rows = job.result(timeout=timeout or _cfg()["bigquery_timeout_seconds"])
    return [dict(row.items()) for row in rows]


def estimate_bytes(sql: str, params: dict[str, Any] | None = None) -> int:
    """Bytes the query would scan. Dry run: reads nothing, costs nothing."""
    _assert_read_only(sql)
    client = get_client()
    job = client.query(sql, job_config=_job_config(params, dry_run=True, max_bytes=None))
    return int(job.total_bytes_processed or 0)


def execute_dml(
    sql: str,
    params: dict[str, Any] | None = None,
    *,
    timeout: float | None = None,
) -> int:
    """Run one MERGE/INSERT/UPDATE/DELETE. The concept upload is the only caller.

    Separate from `query()` on purpose: writes need an explicit door. BigQuery
    has no multi-statement transaction, so a sequence of calls is not atomic.
    """
    body = _LEADING_COMMENTS.sub("", sql, count=1).lstrip()
    if not _DML_START.match(body):
        raise ValueError("execute_dml takes a single MERGE, INSERT, UPDATE or DELETE")
    if ";" in body.rstrip().rstrip(";"):
        raise ValueError("Only one statement per call")

    client = get_client()
    job = client.query(sql, job_config=_job_config(params, dry_run=False, max_bytes=None))
    job.result(timeout=timeout or _cfg()["bigquery_timeout_seconds"])
    return int(job.num_dml_affected_rows or 0)


def ping() -> dict[str, Any]:
    """Status for /api/health. Never raises."""
    if not is_configured():
        return {"configured": False}
    try:
        estimate_bytes("SELECT 1")
    except BigQueryUnavailable as exc:
        return {"configured": True, "reachable": False, "error": str(exc)}
    except Exception as exc:  # noqa: BLE001
        logger.warning("BigQuery ping failed: %s", exc)
        return {"configured": True, "reachable": False, "error": exc.__class__.__name__}
    return {"configured": True, "reachable": True, "dataset": dataset_path()}
