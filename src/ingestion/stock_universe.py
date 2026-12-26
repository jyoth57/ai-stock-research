from __future__ import annotations

import json
import logging
import re
import threading
import time
from datetime import date, datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from typing import Any
from zipfile import BadZipFile, ZipFile
from zoneinfo import ZoneInfo

import pandas as pd
import requests

from src.core.settings import settings
from src.ingestion.bse_downloader import BSE_UDIFF_URL
from src.ingestion.nse_downloader import NSE_UDIFF_BHAV_URL, _HEADERS
from src.market.instruments import is_company_equity

log = logging.getLogger(__name__)
INDIA_TZ = ZoneInfo("Asia/Kolkata")
CACHE_PATH = settings.stock_universe_cache_path
CACHE_TTL_SECONDS = 6 * 60 * 60
LOOKBACK_DAYS = 10
MAX_RESPONSE_BYTES = 16 * 1024 * 1024
_LOCK = threading.RLock()
_MEMORY_CACHE: dict[str, Any] | None = None
_MEMORY_CACHE_AT = 0.0


class StockUniverseUnavailable(RuntimeError):
    pass


def _nse_symbols(
    trading_date: date,
    session: requests.Session,
) -> tuple[set[str], dict[str, str], dict[str, str]] | None:
    url = NSE_UDIFF_BHAV_URL.format(yyyymmdd=trading_date.strftime("%Y%m%d"))
    try:
        response = session.get(url, timeout=(5, 20))
        if response.status_code == 404:
            return None
        response.raise_for_status()
        if len(response.content) > MAX_RESPONSE_BYTES:
            raise StockUniverseUnavailable("NSE BhavCopy exceeded the size limit")
        with ZipFile(BytesIO(response.content)) as archive:
            csv_names = [name for name in archive.namelist() if name.lower().endswith(".csv")]
            if not csv_names:
                raise StockUniverseUnavailable("NSE BhavCopy archive contains no CSV")
            frame = pd.read_csv(archive.open(csv_names[0]), dtype=str)
    except (requests.RequestException, BadZipFile, OSError, ValueError, pd.errors.ParserError) as exc:
        raise StockUniverseUnavailable("Could not read the NSE stock universe") from exc

    required = {"FinInstrmTp", "TckrSymb", "SctySrs", "ISIN", "FinInstrmNm"}
    if not required.issubset(frame.columns):
        raise StockUniverseUnavailable("NSE BhavCopy is missing stock classification fields")
    frame = frame[
        frame.apply(
            lambda row: is_company_equity(
                exchange="NSE",
                instrument_type=str(row["FinInstrmTp"]),
                series=str(row["SctySrs"]),
                isin=str(row["ISIN"]),
                instrument_name=str(row["FinInstrmNm"]),
            ),
            axis=1,
        )
    ]
    company_names = {
        str(row["TckrSymb"]).strip().upper(): str(row["FinInstrmNm"]).strip()
        for row in frame.to_dict("records")
        if str(row["TckrSymb"]).strip()
    }
    symbols = set(company_names)
    return symbols, {symbol: symbol for symbol in symbols}, company_names


def _bse_symbols(
    trading_date: date,
    session: requests.Session,
) -> tuple[set[str], dict[str, str], dict[str, str]] | None:
    url = BSE_UDIFF_URL.format(yyyymmdd=trading_date.strftime("%Y%m%d"))
    try:
        response = session.get(url, timeout=(5, 20))
        if response.status_code == 404:
            return None
        response.raise_for_status()
        if "html" in response.headers.get("Content-Type", "").lower() or response.content.lstrip()[:1] == b"<":
            return None  # holiday: BSE serves a web page instead of a 404
        if len(response.content) > MAX_RESPONSE_BYTES:
            raise StockUniverseUnavailable("BSE BhavCopy exceeded the size limit")
        frame = pd.read_csv(BytesIO(response.content), dtype=str)
    except (requests.RequestException, OSError, ValueError, pd.errors.ParserError) as exc:
        raise StockUniverseUnavailable("Could not read the BSE stock universe") from exc

    required = {"FinInstrmTp", "FinInstrmId", "SctySrs", "ISIN", "FinInstrmNm"}
    if not required.issubset(frame.columns):
        raise StockUniverseUnavailable("BSE BhavCopy is missing stock classification fields")
    display_symbols: dict[str, str] = {}
    company_names: dict[str, str] = {}
    for row in frame.to_dict("records"):
        if is_company_equity(
            exchange="BSE",
            instrument_type=str(row["FinInstrmTp"]),
            series=str(row["SctySrs"]),
            isin=str(row["ISIN"]),
            instrument_name=str(row["FinInstrmNm"]),
        ):
            code = str(row["FinInstrmId"]).strip()
            if code.isdigit():
                symbol = f"BSE_{code}"
                name = str(row["FinInstrmNm"]).strip()
                ticker = str(row.get("TckrSymb", "")).strip().upper()
                if ticker in {"", "NAN", "NONE"}:
                    ticker = name or f"BSE Scrip {code}"
                display_symbols[symbol] = ticker
                company_names[symbol] = name
    return set(display_symbols), display_symbols, company_names


def _fetch_exchange_symbols(
    exchange: str,
    *,
    today: date | None = None,
    session: requests.Session | None = None,
) -> tuple[date, set[str], dict[str, str], dict[str, str]]:
    today = today or datetime.now(INDIA_TZ).date()
    owns_session = session is None
    session = session or requests.Session()
    if exchange == "NSE":
        session.headers.update(_HEADERS)
        fetch = _nse_symbols
    elif exchange == "BSE":
        session.headers.update({
            "User-Agent": _HEADERS["User-Agent"],
            "Accept": "*/*",
            "Referer": "https://www.bseindia.com/",
        })
        fetch = _bse_symbols
    else:
        raise ValueError(f"Unsupported exchange: {exchange}")

    try:
        last_error: Exception | None = None
        for offset in range(LOOKBACK_DAYS):
            trading_date = today - timedelta(days=offset)
            if trading_date.weekday() >= 5:
                continue
            try:
                result = fetch(trading_date, session)
            except StockUniverseUnavailable as exc:
                last_error = exc
                break
            if result:
                symbols, display_symbols, company_names = result
                return trading_date, symbols, display_symbols, company_names
        if last_error:
            raise last_error
        raise StockUniverseUnavailable(f"No recent {exchange} stock BhavCopy was available")
    finally:
        if owns_session:
            session.close()


def _read_cache() -> dict[str, Any] | None:
    try:
        cached = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        if cached.get("schema_version") != 1:
            return None
        if not cached.get("symbols", {}).get("NSE") or not cached.get("symbols", {}).get("BSE"):
            return None
        return cached
    except (OSError, ValueError, AttributeError, TypeError):
        return None


def get_stock_universe(*, force_refresh: bool = False) -> dict[str, Any]:
    """Return the cached NSE/BSE common-stock set, refreshing it outside API handlers."""
    global _MEMORY_CACHE, _MEMORY_CACHE_AT
    with _LOCK:
        if (
            not force_refresh
            and _MEMORY_CACHE
            and _MEMORY_CACHE.get("display_symbols")
            and time.monotonic() - _MEMORY_CACHE_AT < CACHE_TTL_SECONDS
        ):
            return _MEMORY_CACHE

        cached = _read_cache()
        if not force_refresh and cached:
            try:
                refreshed_at = datetime.fromisoformat(cached["refreshed_at"])
                age = (datetime.now(timezone.utc) - refreshed_at.astimezone(timezone.utc)).total_seconds()
                if age < CACHE_TTL_SECONDS and cached.get("display_symbols"):
                    _MEMORY_CACHE = cached
                    _MEMORY_CACHE_AT = time.monotonic()
                    return cached
            except (KeyError, TypeError, ValueError):
                cached = None

        try:
            nse_date, nse_symbols, nse_display, nse_names = _fetch_exchange_symbols("NSE")
            bse_date, bse_symbols, bse_display, bse_names = _fetch_exchange_symbols("BSE")
            result = {
                "schema_version": 1,
                "source": "NSE and BSE official daily equity BhavCopy",
                "refreshed_at": datetime.now(timezone.utc).isoformat(),
                "as_of": {"NSE": nse_date.isoformat(), "BSE": bse_date.isoformat()},
                "symbols": {"NSE": sorted(nse_symbols), "BSE": sorted(bse_symbols)},
                "display_symbols": {**nse_display, **bse_display},
                "company_names": {**nse_names, **bse_names},
            }
            CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
            temp_path = CACHE_PATH.with_suffix(".json.tmp")
            temp_path.write_text(json.dumps(result), encoding="utf-8")
            temp_path.replace(CACHE_PATH)
            _MEMORY_CACHE = result
            _MEMORY_CACHE_AT = time.monotonic()
            return result
        except (OSError, requests.RequestException, StockUniverseUnavailable) as exc:
            if cached:
                log.warning("Using cached stock universe after exchange refresh failed: %s", exc)
                _MEMORY_CACHE = cached
                _MEMORY_CACHE_AT = time.monotonic()
                return cached
            raise StockUniverseUnavailable("Could not determine current NSE/BSE stock universe") from exc


def refresh_stock_universe(*, force: bool = False) -> dict[str, Any]:
    return get_stock_universe(force_refresh=force)


def read_stock_universe() -> dict[str, Any]:
    """Read the last ingested universe without performing network I/O."""
    global _MEMORY_CACHE, _MEMORY_CACHE_AT
    with _LOCK:
        if _MEMORY_CACHE:
            return _MEMORY_CACHE
        cached = _read_cache()
        if not cached:
            raise StockUniverseUnavailable("The NSE/BSE stock universe has not been refreshed yet")
        _MEMORY_CACHE = cached
        _MEMORY_CACHE_AT = time.monotonic()
        return cached


def current_stock_symbols() -> set[str]:
    universe = read_stock_universe()
    return set(universe["symbols"]["NSE"]) | set(universe["symbols"]["BSE"])


if __name__ == "__main__":
    snapshot = refresh_stock_universe(force=True)
    print(
        f"Stock universe refreshed: NSE={len(snapshot['symbols']['NSE'])}, "
        f"BSE={len(snapshot['symbols']['BSE'])}, as_of={snapshot['as_of']}"
    )
