from __future__ import annotations

import logging
import sqlite3
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Callable

import pandas as pd
import requests

from src.core.settings import settings
from src.ingestion import bse_downloader, nse_downloader

log = logging.getLogger(__name__)
LEDGER_PATH = settings.market_ingestion_ledger_path
RAW_DATA_DIR = settings.raw_data_dir
PRICE_COLUMNS = ["Open", "High", "Low", "Close", "Volume"]


def open_ledger(path: Path = LEDGER_PATH) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=30)
    connection.executescript("""
        CREATE TABLE IF NOT EXISTS archive_coverage (
            exchange TEXT NOT NULL, trade_date TEXT NOT NULL, scope TEXT NOT NULL,
            processed_at TEXT NOT NULL,
            PRIMARY KEY (exchange, trade_date, scope)
        );
        CREATE TABLE IF NOT EXISTS asset_coverage (
            exchange TEXT NOT NULL, symbol TEXT NOT NULL,
            first_date TEXT NOT NULL, last_date TEXT NOT NULL, candle_count INTEGER NOT NULL,
            last_checked_at TEXT NOT NULL, last_modified_at TEXT,
            last_inserted INTEGER NOT NULL, last_updated INTEGER NOT NULL,
            PRIMARY KEY (exchange, symbol)
        );
        CREATE TABLE IF NOT EXISTS download_schedule (
            id INTEGER PRIMARY KEY CHECK(id=1), config_json TEXT NOT NULL,
            last_attempted_date TEXT
        );
    """)
    return connection


def _upsert_symbol(
    exchange: str, symbol: str, incoming: pd.DataFrame, raw_dir: Path,
    connection: sqlite3.Connection,
) -> tuple[int, int]:
    raw_dir.mkdir(parents=True, exist_ok=True)
    path = raw_dir / f"{symbol}.parquet"
    incoming = incoming.set_index("Date")[PRICE_COLUMNS].sort_index()
    incoming.index = pd.to_datetime(incoming.index)
    incoming = incoming.loc[~incoming.index.duplicated(keep="last")]
    if path.exists():
        existing = pd.read_parquet(path)
        if "Date" in existing.columns:
            existing = existing.set_index("Date")
        if not isinstance(existing.index, pd.DatetimeIndex):
            raise ValueError(f"Existing market data has no date index: {path.name}")
        existing.index = pd.to_datetime(existing.index)
        existing = existing[PRICE_COLUMNS].loc[lambda frame: ~frame.index.duplicated(keep="last")].sort_index()
    else:
        existing = pd.DataFrame(columns=PRICE_COLUMNS, index=pd.DatetimeIndex([], name="Date"))

    inserted = int((~incoming.index.isin(existing.index)).sum())
    common = incoming.index.intersection(existing.index)
    previous = existing.reindex(common)
    current = incoming.reindex(common)
    equal = previous.eq(current) | (previous.isna() & current.isna())
    updated = int((~equal.all(axis=1)).sum())
    merged = pd.concat([existing.loc[~existing.index.isin(incoming.index)], incoming]).sort_index()
    merged.index.name = "Date"
    if inserted or updated or not path.exists():
        temp_path = path.with_suffix(".parquet.tmp")
        merged.to_parquet(temp_path, engine="pyarrow", compression="snappy")
        temp_path.replace(path)
    checked_at = datetime.now(timezone.utc).isoformat()
    modified_at = checked_at if inserted or updated else None
    connection.execute("""
        INSERT INTO asset_coverage VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(exchange, symbol) DO UPDATE SET
          first_date=excluded.first_date, last_date=excluded.last_date,
          candle_count=excluded.candle_count, last_checked_at=excluded.last_checked_at,
          last_modified_at=COALESCE(excluded.last_modified_at, asset_coverage.last_modified_at),
          last_inserted=excluded.last_inserted, last_updated=excluded.last_updated
    """, (exchange, symbol, merged.index.min().date().isoformat(), merged.index.max().date().isoformat(),
          len(merged), checked_at, modified_at, inserted, updated))
    return inserted, updated


def _refresh_weekly(raw_dir: Path, exchange: str, selected: list[str] | None) -> None:
    paths = (raw_dir / f"{symbol}.parquet" for symbol in selected) if selected is not None else raw_dir.glob("*.parquet")
    weekly_dir = raw_dir.parent / "weekly"
    weekly_dir.mkdir(parents=True, exist_ok=True)
    for path in paths:
        if not path.exists() or (exchange == "BSE") != path.stem.startswith("BSE_"):
            continue
        frame = pd.read_parquet(path)
        frame.index = pd.to_datetime(frame.index)
        weekly = frame.resample("W").agg({"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"}).dropna(subset=["Close"])
        weekly.to_parquet(weekly_dir / path.name, engine="pyarrow", compression="snappy")


def _existing_dates(symbols: list[str] | None, raw_dir: Path) -> set[date]:
    if not symbols:
        return set()
    common: set[date] | None = None
    for symbol in symbols:
        path = raw_dir / f"{symbol}.parquet"
        if not path.exists():
            return set()
        try:
            frame = pd.read_parquet(path, columns=["Date"])
            dates = pd.to_datetime(frame["Date"] if "Date" in frame.columns else frame.index, errors="coerce")
            available = {value.date() for value in pd.DatetimeIndex(dates).dropna()}
        except Exception:
            log.exception("Could not check existing market history: %s", path.name)
            return set()
        common = available if common is None else common.intersection(available)
        if not common:
            return set()
    return common or set()


def download_exchange(
    exchange: str, start: str, end: str, symbols: list[str] | None = None,
    interval: str = "1d", on_progress: Callable[[int, int, str], bool] | None = None,
    raw_dir: Path = RAW_DATA_DIR, ledger_path: Path = LEDGER_PATH, refresh_recent_sessions: int = 0,
) -> dict:
    if exchange not in {"NSE", "BSE"}:
        raise ValueError(f"Unsupported exchange: {exchange}")
    if interval not in {"1d", "1w"}:
        raise ValueError(f"Unsupported interval: {interval}")
    selected = sorted({symbol.strip().upper() for symbol in symbols}) if symbols is not None else None
    scope = ",".join(selected) if selected is not None else "*"
    days = list(nse_downloader._trading_days(date.fromisoformat(start), date.fromisoformat(end)))
    refresh_days = set(days[-refresh_recent_sessions:]) if refresh_recent_sessions > 0 else set()
    existing_dates = _existing_dates(selected, raw_dir)
    connection = open_ledger(ledger_path)
    session = requests.Session()
    session.headers.update(nse_downloader._HEADERS)
    fetch = nse_downloader._fetch_bhav if exchange == "NSE" else bse_downloader._fetch_bhav
    frames: list[pd.DataFrame] = []
    pending_days: list[str] = []
    result = {"symbols_saved": 0, "inserted": 0, "updated": 0, "skipped_days": 0,
              "unavailable_days": 0, "unavailable_dates": [], "cancelled": False}
    saved_symbols: set[str] = set()

    def flush() -> None:
        if frames:
            data = pd.concat(frames, ignore_index=True)
            for symbol, rows in data.groupby("Symbol"):
                inserted, updated = _upsert_symbol(exchange, str(symbol), rows, raw_dir, connection)
                result["inserted"] += inserted
                result["updated"] += updated
                saved_symbols.add(str(symbol))
        stamp = datetime.now(timezone.utc).isoformat()
        connection.executemany("INSERT OR REPLACE INTO archive_coverage VALUES (?, ?, ?, ?)",
                               [(exchange, day, scope, stamp) for day in pending_days])
        connection.commit()
        frames.clear()
        pending_days.clear()

    try:
        for index, trading_date in enumerate(days, start=1):
            day = trading_date.isoformat()
            covered = connection.execute(
                "SELECT 1 FROM archive_coverage WHERE exchange=? AND trade_date=? AND scope IN (?, '*') LIMIT 1",
                (exchange, day, scope),
            ).fetchone()
            if (covered or trading_date in existing_dates) and trading_date not in refresh_days:
                result["skipped_days"] += 1
            else:
                frame = fetch(trading_date, session)
                if frame is None:
                    result["unavailable_days"] += 1
                    result["unavailable_dates"].append(day)
                else:
                    if selected is not None:
                        frame = frame[frame["Symbol"].isin(selected)]
                    if not frame.empty:
                        frames.append(frame)
                    pending_days.append(day)
                time.sleep(nse_downloader.REQUEST_DELAY)
            if len(pending_days) >= 20:
                flush()
            if on_progress and on_progress(index, len(days), day) is False:
                result["cancelled"] = True
                break
        flush()
        if interval == "1w":
            _refresh_weekly(raw_dir, exchange, selected)
        result["symbols_saved"] = len(saved_symbols)
        return result
    finally:
        session.close()
        connection.close()


def coverage_summary(path: Path = LEDGER_PATH, limit: int = 100, search: str = "", exchange: str | None = None, offset: int = 0) -> dict:
    connection = open_ledger(path)
    connection.row_factory = sqlite3.Row
    try:
        exchanges = [dict(row) for row in connection.execute("""
            SELECT exchange, COUNT(*) AS symbols, MIN(first_date) AS first_date,
                   MAX(last_date) AS last_date, MAX(last_checked_at) AS last_checked_at,
                   MAX(last_modified_at) AS last_modified_at, SUM(candle_count) AS candles
            FROM asset_coverage GROUP BY exchange ORDER BY exchange
        """)]
        where = "WHERE symbol LIKE ?"
        params: list = [f"%{search.strip()}%"]
        if exchange:
            where += " AND exchange = ?"
            params.append(exchange)
        total = connection.execute(f"SELECT COUNT(*) FROM asset_coverage {where}", params).fetchone()[0]
        assets = [dict(row) for row in connection.execute(
            f"SELECT * FROM asset_coverage {where} ORDER BY symbol, exchange LIMIT ? OFFSET ?",
            [*params, limit, offset],
        )]
        return {"exchanges": exchanges, "assets": assets, "total": total, "offset": offset}
    finally:
        connection.close()


def inventory_existing(raw_dir: Path = RAW_DATA_DIR, ledger_path: Path = LEDGER_PATH) -> dict:
    connection = open_ledger(ledger_path)
    checked_at = datetime.now(timezone.utc).isoformat()
    result = {"inventoried": 0, "unreadable": 0}
    try:
        for path in raw_dir.glob("*.parquet"):
            symbol = path.stem
            exchange = "BSE" if symbol.startswith("BSE_") else "NSE"
            if connection.execute("SELECT 1 FROM asset_coverage WHERE exchange=? AND symbol=?", (exchange, symbol)).fetchone():
                continue
            try:
                frame = pd.read_parquet(path, columns=["Date"])
                dates = pd.to_datetime(frame["Date"] if "Date" in frame.columns else frame.index, errors="coerce")
                dates = pd.DatetimeIndex(dates).dropna().unique()
                if dates.empty:
                    continue
                modified_at = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat()
                connection.execute("INSERT INTO asset_coverage VALUES (?, ?, ?, ?, ?, ?, ?, 0, 0)",
                                   (exchange, symbol, dates.min().date().isoformat(), dates.max().date().isoformat(),
                                    len(dates), checked_at, modified_at))
                result["inventoried"] += 1
                if result["inventoried"] % 50 == 0:
                    connection.commit()
            except Exception:
                log.exception("Could not inventory existing market data: %s", path.name)
                result["unreadable"] += 1
        connection.commit()
        return result
    finally:
        connection.close()