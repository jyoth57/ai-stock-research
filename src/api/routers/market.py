"""market router — overview and sector summaries"""
from __future__ import annotations
from fastapi import APIRouter
from src.api.serialization import dataframe_records, json_safe
from src.api.services.stock_filter import only_stocks, stock_symbols
from src.database.duckdb_store import get_store

router = APIRouter(tags=["market"])


@router.get("/overview")
def overview():
    df = only_stocks(get_store().get_signals())
    return json_safe({
        "total":        len(df),
        "advancing":    int((df["pct_1d"] > 0).sum()),
        "declining":    int((df["pct_1d"] < 0).sum()),
        "volume_spikes":int(df["volume_spike"].sum()),
        "breakouts":    int(df["breakout"].sum()),
        "avg_score":    round(float(df["momentum_score"].mean()), 1),
        "data_as_of":   get_store().get_data_as_of(),
    })


@router.get("/sectors")
def sectors():
    return dataframe_records(get_store().get_sector_data(stock_symbols=sorted(stock_symbols())))
