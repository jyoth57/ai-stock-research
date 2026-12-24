from __future__ import annotations

import pandas as pd

from src.api.routers import screener, stocks
from src.api.services import stock_filter


def test_scan_enriches_legacy_signals_from_recent_ohlcv(monkeypatch):
    store = type(
        "Store",
        (),
        {
            "get_signals": lambda self, **kwargs: pd.DataFrame([
                {"symbol": "BSE_516082", "last_close": 120.0, "breakout": True,
                 "volume_ratio": 1.4, "volume_spike": False, "momentum_score": 72.0}
            ]),
            "get_breakout_context": lambda self, symbols: pd.DataFrame([
                {"symbol": "BSE_516082", "as_of": pd.Timestamp("2026-12-24").date(),
                 "last_close": 121.0, "breakout_level": 119.0, "volume_ratio": 2.0,
                 "breakout": True, "volume_spike": True}
            ]),
        },
    )()
    monkeypatch.setattr(screener, "get_store", lambda: store)
    monkeypatch.setattr(stock_filter, "current_stock_symbols", lambda: {"BSE_516082"})
    monkeypatch.setattr(stock_filter, "read_stock_universe", lambda: {
        "display_symbols": {"BSE_516082": "NRAIL"},
        "company_names": {"BSE_516082": "N.R.AGARWAL INDUSTRIES LTD."},
    })

    rows = screener.scan(
        volume_spike=False,
        above_50dma=False,
        near_high=False,
        breakout=False,
        big_mover=False,
        min_score=0,
        min_vol_ratio=0,
        include_breakout_context=True,
    )

    assert rows[0]["symbol"] == "BSE_516082"
    assert rows[0]["display_symbol"] == "NRAIL"
    assert rows[0]["company_name"] == "N.R.AGARWAL INDUSTRIES LTD."
    assert rows[0]["exchange"] == "BSE"
    assert rows[0]["as_of"] == "2026-12-24"
    assert rows[0]["last_close"] == 121.0
    assert rows[0]["breakout_level"] == 119.0
    assert rows[0]["volume_ratio"] == 2.0
    assert rows[0]["breakout"] is True
    assert rows[0]["volume_spike"] is True


def test_symbol_list_keeps_legacy_response_and_can_include_labels(monkeypatch):
    monkeypatch.setattr(
        stocks,
        "get_store",
        lambda: type("Store", (), {"get_symbols": lambda self: ["BSE_516082", "RELIANCE"]})(),
    )
    monkeypatch.setattr(stock_filter, "current_stock_symbols", lambda: {"BSE_516082", "RELIANCE"})
    monkeypatch.setattr(stock_filter, "read_stock_universe", lambda: {
        "display_symbols": {"BSE_516082": "NRAIL", "RELIANCE": "RELIANCE"},
        "company_names": {"BSE_516082": "N.R.AGARWAL INDUSTRIES LTD.", "RELIANCE": "Reliance Industries Limited"},
    })

    assert stocks.list_symbols(include_labels=False) == ["BSE_516082", "RELIANCE"]
    assert stocks.list_symbols(include_labels=True)[0] == {
        "symbol": "BSE_516082",
        "display_symbol": "NRAIL",
        "company_name": "N.R.AGARWAL INDUSTRIES LTD.",
        "exchange": "BSE",
    }