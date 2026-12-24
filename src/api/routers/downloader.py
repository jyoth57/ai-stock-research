"""downloader.py
---------------
FastAPI router for triggering and monitoring live NSE data downloads.

Endpoints
---------
  POST /api/downloader/start      Start a background download job
  GET  /api/downloader/status     Poll job progress (percentage, current date, etc.)
  POST /api/downloader/cancel     Request cancellation of a running job

The download runs in a daemon thread so it never blocks the API event loop.
Progress is stored in a module-level dict that the /status endpoint reads.

Universe options
----------------
  large_cap   Nifty 50      (50 stocks)
  mid_cap     Nifty Next 50 (50 stocks, rank 51-100)
  large_mid   Nifty 100     (100 stocks)
  all         Every EQ-series stock in Bhavcopy (~2 600+ symbols)

Interval options
----------------
  1d   Daily OHLCV (default)
  1w   Weekly OHLCV (resampled from daily before writing Parquet)
"""

from __future__ import annotations

import threading
import time
import json
import logging
from datetime import date, datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from src.core.constants import NIFTY_50, NIFTY_NEXT_50

router = APIRouter(tags=["downloader"])
log = logging.getLogger(__name__)
INDIA_TIME = timezone(timedelta(hours=5, minutes=30))

# ---------------------------------------------------------------------------
# Universe definitions
# ---------------------------------------------------------------------------

UNIVERSES: dict[str, list[str] | None] = {
    "large_cap": NIFTY_50,
    "mid_cap":   NIFTY_NEXT_50,
    "large_mid": NIFTY_50 + NIFTY_NEXT_50,
    "all":       None,   # passes symbols=None to download_all → every EQ stock
}

UNIVERSE_LABELS: dict[str, str] = {
    "large_cap": f"Large Cap — Nifty 50 ({len(NIFTY_50)} stocks)",
    "mid_cap":   f"Mid Cap — Nifty Next 50 ({len(NIFTY_NEXT_50)} stocks)",
    "large_mid": f"Large + Mid — Nifty 100 ({len(NIFTY_50) + len(NIFTY_NEXT_50)} stocks)",
    "all":       "All NSE — every EQ-series stock (~2 600+)",
}

# ---------------------------------------------------------------------------
# Shared job state (single-job model: one download at a time)
# ---------------------------------------------------------------------------

_state: dict = {
    "status":          "idle",   # idle | running | building_db | done | error | cancelled
    "total_days":      0,
    "completed_days":  0,
    "symbols_saved":   0,
    "current_date":    None,
    "error":           None,
    "started_at":      None,
    "universe_label":  None,
    "interval":        None,
    "cancelled":       False,
    "current_exchange": None,
    "inserted_rows": 0,
    "updated_rows": 0,
    "unavailable_days": 0,
    "unavailable_dates": [],
    "skipped_days": 0,
}
_lock = threading.Lock()


# ---------------------------------------------------------------------------
# Request / Response schemas
# ---------------------------------------------------------------------------

class DownloadRequest(BaseModel):
    universe:   Literal["large_cap", "mid_cap", "large_mid", "all"] = "large_cap"
    universes: list[Literal["large_cap", "mid_cap", "large_mid", "all"]] | None = None
    exchanges: list[Literal["NSE", "BSE"]] = Field(default_factory=lambda: ["NSE"], min_length=1)
    start:      str = Field(description="Start date YYYY-MM-DD")
    end:        str | None = Field(None, description="End date YYYY-MM-DD (default: today)")
    interval:   Literal["1d", "1w"] = "1d"
    rebuild_db: bool = Field(True, description="Rebuild DuckDB signals after download")
    refresh_recent_sessions: int = Field(3, ge=0, le=20)
    automatic_updates: bool = True


class ScheduleRequest(BaseModel):
    enabled: bool


def _nse_symbols(req: DownloadRequest) -> list[str] | None:
    selected_universes = req.universes if req.universes is not None else [req.universe]
    if "all" in selected_universes:
        return None
    return sorted({symbol for universe in selected_universes for symbol in (UNIVERSES[universe] or [])})


# ---------------------------------------------------------------------------
# Background worker
# ---------------------------------------------------------------------------

def _run_download(req: DownloadRequest) -> None:
    """Runs in a daemon thread; updates _state throughout."""
    from src.ingestion.market_downloader import download_exchange, inventory_existing

    symbols = _nse_symbols(req)
    end_date = req.end or date.today().isoformat()

    try:
        inventory_existing()
        from src.ingestion.nse_downloader import _trading_days
        days_per_exchange = sum(1 for _ in _trading_days(date.fromisoformat(req.start), date.fromisoformat(end_date)))
        for exchange_index, exchange in enumerate(dict.fromkeys(req.exchanges)):
            with _lock:
                _state["current_exchange"] = exchange

            def _on_progress(completed: int, total: int, current_date: str) -> bool:
                with _lock:
                    _state["completed_days"] = exchange_index * days_per_exchange + completed
                    _state["current_date"] = current_date
                    return not _state["cancelled"]

            results = download_exchange(
                exchange=exchange, start=req.start, end=end_date,
                symbols=symbols if exchange == "NSE" else None,
                interval=req.interval, on_progress=_on_progress,
                refresh_recent_sessions=req.refresh_recent_sessions,
            )
            with _lock:
                _state["symbols_saved"] += results["symbols_saved"]
                _state["inserted_rows"] += results["inserted"]
                _state["updated_rows"] += results["updated"]
                _state["unavailable_days"] += results["unavailable_days"]
                _state["skipped_days"] += results.get("skipped_days", 0)
                _state["unavailable_dates"].extend(
                    {"exchange": exchange, "date": day} for day in results.get("unavailable_dates", [])
                )
                if _state["cancelled"] or results["cancelled"]:
                    _state["status"] = "cancelled"
                    return

        if req.rebuild_db and (_state["inserted_rows"] or _state["updated_rows"]):
            with _lock:
                _state["status"] = "building_db"
                _state["current_date"] = "Rebuilding signals database…"

            from src.database.duckdb_store import DuckDBStore, DB_PATH, RAW_DATA_DIR
            store = DuckDBStore(db_path=DB_PATH, raw_dir=RAW_DATA_DIR, read_only=False)
            try:
                store.build()
            finally:
                store.close()

        with _lock:
            _state["status"] = "done_with_gaps" if _state["unavailable_days"] else "done"
            _state["current_date"] = None
            _state["current_exchange"] = None

    except Exception as exc:
        with _lock:
            _state["status"] = "error"
            _state["error"] = str(exc)


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/universes")
def list_universes() -> dict:
    """Return available universe options with stock counts."""
    return {
        key: {
            "label":       UNIVERSE_LABELS[key],
            "stock_count": len(syms) if syms is not None else "~2 600+",
        }
        for key, syms in UNIVERSES.items()
    }


@router.post("/start")
def start_download(req: DownloadRequest) -> dict:
    return _start_download(req, save_schedule=True)


def _start_download(req: DownloadRequest, save_schedule: bool) -> dict:
    """Start a background data download.  Only one job runs at a time."""
    with _lock:
        if _state["status"] in ("running", "building_db"):
            raise HTTPException(
                status_code=409,
                detail="A download is already running. Cancel it first.",
            )

        # Validate dates
        try:
            start_dt = date.fromisoformat(req.start)
        except ValueError:
            raise HTTPException(status_code=422, detail=f"Invalid start date: {req.start}")

        try:
            end_dt = date.fromisoformat(req.end) if req.end else date.today()
        except ValueError:
            raise HTTPException(status_code=422, detail=f"Invalid end date: {req.end}")
        if start_dt > end_dt:
            raise HTTPException(status_code=422, detail="start must be before end")
        if req.universes is not None and not req.universes and "NSE" in req.exchanges:
            raise HTTPException(status_code=422, detail="Select at least one NSE universe")

        # Estimate trading days for progress bar
        from src.ingestion.nse_downloader import _trading_days
        est_days = sum(1 for _ in _trading_days(start_dt, end_dt)) * len(set(req.exchanges))
        selected_universes = req.universes if req.universes is not None else [req.universe]
        universe_label = ", ".join(UNIVERSE_LABELS[universe] for universe in selected_universes) if "NSE" in req.exchanges else "All BSE equities"

        if save_schedule:
            from src.ingestion.market_downloader import open_ledger
            with open_ledger() as connection:
                connection.execute("""
                    INSERT INTO download_schedule (id, config_json) VALUES (1, ?)
                    ON CONFLICT(id) DO UPDATE SET config_json=excluded.config_json
                """, (req.model_dump_json(),))

        # Reset state
        _state.update({
            "status":         "running",
            "total_days":     est_days,
            "completed_days": 0,
            "symbols_saved":  0,
            "current_date":   req.start,
            "error":          None,
            "started_at":     time.time(),
            "universe_label": universe_label,
            "interval":       req.interval,
            "cancelled":      False,
            "current_exchange": None,
            "inserted_rows": 0,
            "updated_rows": 0,
            "unavailable_days": 0,
            "unavailable_dates": [],
            "skipped_days": 0,
        })

    thread = threading.Thread(target=_run_download, args=(req,), daemon=True)
    thread.start()

    return {
        "message":      "Download started",
        "universe":     universe_label,
        "exchanges":    list(dict.fromkeys(req.exchanges)),
        "interval":     req.interval,
        "start":        req.start,
        "end":          req.end or date.today().isoformat(),
        "trading_days": est_days,
    }


@router.get("/status")
def get_status() -> dict:
    """Return current download job state for progress bar polling."""
    with _lock:
        snap = dict(_state)

    pct = 0
    if snap["total_days"] > 0:
        pct = round(snap["completed_days"] / snap["total_days"] * 100, 1)
    elif snap["status"] in ("building_db", "building_technicals"):
        pct = 99.0   # Show "almost done" while rebuilding DB / computing indicators
    elif snap["status"] == "done":
        pct = 100.0

    elapsed: float | None = None
    if snap["started_at"]:
        elapsed = round(time.time() - snap["started_at"], 1)

    return {
        "status":         snap["status"],
        "pct":            pct,
        "completed_days": snap["completed_days"],
        "total_days":     snap["total_days"],
        "symbols_saved":  snap["symbols_saved"],
        "current_date":   snap["current_date"],
        "universe_label": snap["universe_label"],
        "interval":       snap["interval"],
        "error":          snap["error"],
        "elapsed_sec":    elapsed,
        "current_exchange": snap["current_exchange"],
        "inserted_rows": snap["inserted_rows"],
        "updated_rows": snap["updated_rows"],
        "unavailable_days": snap["unavailable_days"],
        "unavailable_dates": snap["unavailable_dates"],
        "skipped_days": snap["skipped_days"],
    }


@router.get("/coverage")
def get_coverage(limit: int = 100, offset: int = 0, search: str = "", exchange: Literal["NSE", "BSE"] | None = None) -> dict:
    from src.ingestion.market_downloader import coverage_summary
    return coverage_summary(limit=max(1, min(limit, 1000)), offset=max(0, offset), search=search, exchange=exchange)


@router.get("/schedule")
def get_schedule() -> dict:
    from src.ingestion.market_downloader import open_ledger
    with open_ledger() as connection:
        row = connection.execute("SELECT config_json, last_attempted_date FROM download_schedule WHERE id=1").fetchone()
    if not row:
        return {"enabled": False, "configured": False, "time_ist": "19:00", "last_attempted_date": None}
    config = json.loads(row[0])
    return {"enabled": config.get("automatic_updates", True), "configured": True,
            "exchanges": config.get("exchanges", ["NSE"]), "time_ist": "19:00", "last_attempted_date": row[1]}


@router.put("/schedule")
def update_schedule(req: ScheduleRequest) -> dict:
    from src.ingestion.market_downloader import open_ledger
    with open_ledger() as connection:
        row = connection.execute("SELECT config_json FROM download_schedule WHERE id=1").fetchone()
        if not row:
            raise HTTPException(status_code=409, detail="Start a download first to save exchange and universe settings.")
        config = json.loads(row[0])
        config["automatic_updates"] = req.enabled
        connection.execute("UPDATE download_schedule SET config_json=? WHERE id=1", (json.dumps(config),))
    return get_schedule()


def run_scheduled_update(now: datetime | None = None) -> bool:
    from src.ingestion.market_downloader import open_ledger

    current = (now or datetime.now(INDIA_TIME)).astimezone(INDIA_TIME)
    target = current.date() if current.hour >= 19 else current.date() - timedelta(days=1)
    while target.weekday() >= 5:
        target -= timedelta(days=1)
    with open_ledger() as connection:
        row = connection.execute("SELECT config_json, last_attempted_date FROM download_schedule WHERE id=1").fetchone()
        if not row:
            return False
        config = json.loads(row[0])
        if not config.get("automatic_updates", True) or row[1] == target.isoformat():
            return False
        request = DownloadRequest(**config)
        symbols = _nse_symbols(request)
        latest_dates = []
        for exchange in config.get("exchanges", ["NSE"]):
            scope = ",".join(symbols) if exchange == "NSE" and symbols is not None else "*"
            latest = connection.execute("SELECT MAX(trade_date) FROM archive_coverage WHERE exchange=? AND scope IN (?, '*')", (exchange, scope)).fetchone()[0]
            latest_dates.append(date.fromisoformat(latest) if latest else date.fromisoformat(config["start"]))
        start = min(latest_dates) - timedelta(days=7)
        start = max(start, date.fromisoformat(config["start"]))
        config.update(start=start.isoformat(), end=target.isoformat(), interval="1d")
        if start > target:
            return False
        try:
            _start_download(DownloadRequest(**config), save_schedule=False)
        except HTTPException as exc:
            if exc.status_code == 409:
                return False
            raise
        connection.execute("UPDATE download_schedule SET last_attempted_date=? WHERE id=1", (target.isoformat(),))
        return True


@router.post("/cancel")
def cancel_download() -> dict:
    """Request cancellation of the running download."""
    with _lock:
        if _state["status"] not in ("running", "building_db"):
            raise HTTPException(
                status_code=409,
                detail=f"No active download to cancel (status: {_state['status']})",
            )
        _state["cancelled"] = True

    return {"message": "Cancellation requested — download will stop after the current day."}


def _run_build_technicals() -> None:
    """Background thread: rebuild technicals table + extended_signals view."""
    from src.database.duckdb_store import DuckDBStore, DB_PATH, RAW_DATA_DIR
    store = DuckDBStore(db_path=DB_PATH, raw_dir=RAW_DATA_DIR, read_only=False)
    try:
        store.build_technicals()
        with _lock:
            _state["status"] = "done"
            _state["current_date"] = None
    except Exception as exc:
        with _lock:
            _state["status"] = "error"
            _state["error"] = str(exc)
    finally:
        store.close()


@router.post("/build-technicals")
def build_technicals_endpoint() -> dict:
    """Compute the technicals table and recreate the extended_signals view.

    Runs ``build_technicals()`` in a background thread within this process so
    DuckDB's in-process write lock is respected on Windows.
    Poll ``GET /api/downloader/status`` to track progress.
    """
    with _lock:
        if _state["status"] in ("running", "building_db", "building_technicals"):
            raise HTTPException(
                status_code=409,
                detail=f"A job is already running (status: {_state['status']}). Wait for it to finish.",
            )
        _state.update({
            "status":      "building_technicals",
            "error":       None,
            "started_at":  time.time(),
            "current_date": "Computing technical indicators…",
        })

    threading.Thread(target=_run_build_technicals, daemon=True).start()
    return {
        "message": "build_technicals started. Poll GET /api/downloader/status for progress.",
    }
