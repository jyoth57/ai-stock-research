"""
main.py — FastAPI backend for QuantAI Research Platform
Serves data for the React frontend on http://localhost:8000
"""

from __future__ import annotations

import sys
from pathlib import Path

# Project root on path
_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT))

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
import asyncio
from contextlib import suppress
from starlette.middleware.sessions import SessionMiddleware

from src.api.routers import screener, stocks, market, chat as chat_router
from src.api.routers import auth as auth_router, downloader
from src.api.routers import billing as billing_router
from src.api.routers import events as events_router
from src.core.settings import settings
from src.database.duckdb_store import get_store


@asynccontextmanager
async def lifespan(app: FastAPI):
    store = get_store()
    if not store.is_ready():
        import logging
        logging.getLogger(__name__).warning(
            "DuckDB not ready. Run:  python -m scripts.build_db"
        )
    async def daily_updates():
        import logging
        from src.ingestion.market_downloader import inventory_existing
        from src.ingestion.stock_universe import refresh_stock_universe

        try:
            await asyncio.to_thread(inventory_existing)
        except Exception:
            logging.getLogger(__name__).exception("Could not inventory existing market data")
        while True:
            if settings.is_production:
                try:
                    await asyncio.to_thread(refresh_stock_universe)
                except Exception:
                    logging.getLogger(__name__).exception("Could not refresh the NSE/BSE stock universe")
            try:
                await asyncio.to_thread(downloader.run_scheduled_update)
            except Exception:
                logging.getLogger(__name__).exception("Automatic market update failed")
            await asyncio.sleep(900)

    task = asyncio.create_task(daily_updates())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


app = FastAPI(title="QuantAI Research API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://localhost:5173",
        settings.auth_frontend_url,
    ],
    allow_methods=["*"],
    allow_headers=["*"],
    allow_credentials=True,
)
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.secret_key,
    session_cookie="marketlens_session",
    max_age=8 * 60 * 60,
    same_site="none" if settings.is_production else "lax",
    https_only=settings.app_env == "production",
)

app.include_router(auth_router.router, prefix="/api/auth")
app.include_router(billing_router.router, prefix="/api/billing")
app.include_router(events_router.router, prefix="/api/events")
auth_dependency = [Depends(auth_router.require_auth)]
app.include_router(screener.router, prefix="/api/screener", dependencies=auth_dependency)
app.include_router(stocks.router, prefix="/api/stocks", dependencies=auth_dependency)
app.include_router(market.router, prefix="/api/market", dependencies=auth_dependency)
app.include_router(chat_router.router, prefix="/api/chat", dependencies=auth_dependency)
app.include_router(downloader.router, prefix="/api/downloader", dependencies=auth_dependency)


@app.get("/api/health")
def health():
    return {"status": "ok"}
