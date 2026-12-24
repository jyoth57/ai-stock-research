from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4
import logging
import time

import duckdb

from src.core.settings import settings

_DEFAULT_PATH = settings.audit_duckdb_path
_LOCK = threading.Lock()


def _connect(path: Path) -> duckdb.DuckDBPyConnection:
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = duckdb.connect(str(path))
    connection.execute("""
        CREATE TABLE IF NOT EXISTS llm_usage (
            id VARCHAR PRIMARY KEY,
            created_at TIMESTAMPTZ NOT NULL,
            provider TEXT NOT NULL,
            model TEXT NOT NULL,
            input_tokens BIGINT NOT NULL,
            output_tokens BIGINT NOT NULL,
            total_tokens BIGINT NOT NULL,
            input_cost_usd DOUBLE,
            output_cost_usd DOUBLE,
            total_cost_usd DOUBLE,
            usage_source TEXT NOT NULL,
            status TEXT NOT NULL,
            duration_ms BIGINT NOT NULL
        )
    """)
    return connection


def record_usage(
    usage: dict[str, Any],
    *,
    status: str,
    duration_ms: int,
    path: Path | None = None,
) -> None:
    database = path or _DEFAULT_PATH
    with _LOCK:
        connection = _connect(database)
        try:
            connection.execute("""
                INSERT INTO llm_usage (
                    id, created_at, provider, model, input_tokens, output_tokens,
                    total_tokens, input_cost_usd, output_cost_usd, total_cost_usd,
                    usage_source, status, duration_ms
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                str(uuid4()),
                datetime.now(timezone.utc),
                str(usage.get("provider", "unknown")),
                str(usage.get("model", "unknown")),
                int(usage.get("input_tokens", 0) or 0),
                int(usage.get("output_tokens", 0) or 0),
                int(usage.get("total_tokens", 0) or 0),
                usage.get("input_cost_usd"),
                usage.get("output_cost_usd"),
                usage.get("total_cost_usd"),
                str(usage.get("usage_source", "unknown")),
                status,
                max(0, int(duration_ms)),
            ))
        finally:
            connection.close()


def get_usage(days: int = 30, limit: int = 100, path: Path | None = None) -> dict[str, Any]:
    database = path or _DEFAULT_PATH
    since = datetime.now(timezone.utc) - timedelta(days=days)
    with _LOCK:
        connection = _connect(database)
        try:
            summary_row = connection.execute("""
                SELECT COUNT(*) AS requests,
                       COALESCE(SUM(input_tokens), 0) AS input_tokens,
                       COALESCE(SUM(output_tokens), 0) AS output_tokens,
                       COALESCE(SUM(total_tokens), 0) AS total_tokens,
                       SUM(total_cost_usd) AS total_cost_usd,
                       SUM(CASE WHEN total_cost_usd IS NOT NULL THEN 1 ELSE 0 END) AS priced_requests,
                       COALESCE(AVG(duration_ms), 0) AS average_duration_ms
                FROM llm_usage WHERE created_at >= ?
            """, [since]).fetchone()
            models = _records(connection.execute("""
                SELECT provider, model, COUNT(*) AS requests,
                       SUM(input_tokens) AS input_tokens,
                       SUM(output_tokens) AS output_tokens,
                       SUM(total_tokens) AS total_tokens,
                       SUM(total_cost_usd) AS total_cost_usd
                FROM llm_usage WHERE created_at >= ?
                GROUP BY provider, model ORDER BY requests DESC
            """, [since]))
            records = _records(connection.execute("""
                SELECT created_at, provider, model, input_tokens, output_tokens,
                       total_tokens, input_cost_usd, output_cost_usd, total_cost_usd,
                       usage_source, status, duration_ms
                FROM llm_usage WHERE created_at >= ?
                ORDER BY created_at DESC LIMIT ?
            """, [since, limit]))
        finally:
            connection.close()

    return {
        "period_days": days,
        "summary": {
            "requests": summary_row[0],
            "input_tokens": summary_row[1],
            "output_tokens": summary_row[2],
            "total_tokens": summary_row[3],
            "total_cost_usd": summary_row[4],
            "priced_requests": summary_row[5],
            "average_duration_ms": summary_row[6],
        },
        "models": models,
        "records": records,
    }


def _records(cursor: duckdb.DuckDBPyConnection) -> list[dict[str, Any]]:
    columns = [column[0] for column in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]


_duckdb_record_usage = record_usage
_duckdb_get_usage = get_usage
_log = logging.getLogger(__name__)
_postgres_retry_after = 0.0
_postgres_cooldown_seconds = 30.0

from src.database.audit_store import get_usage as _get_postgres_usage
from src.database.audit_store import record_usage as _record_postgres_usage


def record_usage(
    usage: dict[str, Any],
    *,
    status: str,
    duration_ms: int,
    path: Path | None = None,
) -> None:
    global _postgres_retry_after
    if path is None and time.monotonic() < _postgres_retry_after:
        _duckdb_record_usage(usage, status=status, duration_ms=duration_ms)
        return
    try:
        _record_postgres_usage(usage, status=status, duration_ms=duration_ms, path=path)
    except Exception:
        if path is not None:
            raise
        _postgres_retry_after = time.monotonic() + _postgres_cooldown_seconds
        _log.warning("PostgreSQL audit store unavailable; writing usage to local DuckDB for the next %.0fs", _postgres_cooldown_seconds)
        _duckdb_record_usage(usage, status=status, duration_ms=duration_ms)


def get_usage(days: int = 30, limit: int = 100, path: Path | None = None) -> dict[str, Any]:
    global _postgres_retry_after
    if path is None and time.monotonic() < _postgres_retry_after:
        result = _duckdb_get_usage(days=days, limit=limit)
        result["storage_backend"] = "duckdb_fallback"
        return result
    try:
        return _get_postgres_usage(days=days, limit=limit, path=path)
    except Exception:
        if path is not None:
            raise
        _postgres_retry_after = time.monotonic() + _postgres_cooldown_seconds
        _log.warning("PostgreSQL audit store unavailable; reading usage from local DuckDB for the next %.0fs", _postgres_cooldown_seconds)
        result = _duckdb_get_usage(days=days, limit=limit)
        result["storage_backend"] = "duckdb_fallback"
        return result