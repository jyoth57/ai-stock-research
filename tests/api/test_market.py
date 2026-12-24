from __future__ import annotations

import pandas as pd

from src.api.routers import market


def test_sector_endpoint_serializes_grouped_market_data(monkeypatch):
    expected = pd.DataFrame(
        [{"name": "IT", "size": 2, "avg_pct": 1.25}]
    )
    monkeypatch.setattr(
        market,
        "get_store",
        lambda: type("Store", (), {"get_sector_data": lambda self, stock_symbols=None: expected})(),
    )
    monkeypatch.setattr(market, "stock_symbols", lambda: {"RELIANCE"})

    assert market.sectors() == [{"name": "IT", "size": 2, "avg_pct": 1.25}]


def test_overview_exposes_data_as_of_from_store(monkeypatch):
    signals = pd.DataFrame(
        [{"symbol": "RELIANCE", "pct_1d": 1.0, "volume_spike": True, "breakout": False, "momentum_score": 72.5}]
    )
    store = type(
        "Store",
        (),
        {
            "get_signals": lambda self: signals,
            "get_data_as_of": lambda self: "2026-12-18",
        },
    )()
    monkeypatch.setattr(market, "get_store", lambda: store)
    monkeypatch.setattr(market, "stock_symbols", lambda: {"RELIANCE"})

    assert market.overview()["data_as_of"] == "2026-12-18"