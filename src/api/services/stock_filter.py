from __future__ import annotations

import pandas as pd
from fastapi import HTTPException

from src.ingestion.stock_universe import StockUniverseUnavailable, current_stock_symbols, read_stock_universe


def stock_symbols() -> set[str]:
    try:
        return current_stock_symbols()
    except StockUniverseUnavailable as exc:
        raise HTTPException(
            status_code=503,
            detail={"code": "stock_universe_unavailable", "message": str(exc)},
        ) from exc


def only_stocks(frame: pd.DataFrame, column: str = "symbol") -> pd.DataFrame:
    if frame.empty:
        return frame
    if column not in frame.columns:
        raise HTTPException(status_code=500, detail="Market data is missing its symbol field")
    symbols = stock_symbols()
    return frame[frame[column].astype(str).str.upper().isin(symbols)].copy()


def require_stock(symbol: str) -> str:
    normalized = symbol.strip().upper()
    if normalized not in stock_symbols():
        raise HTTPException(status_code=404, detail=f"No NSE/BSE common-stock data for {normalized}")
    return normalized


def stock_symbol_metadata(symbols: list[str]) -> list[dict[str, str]]:
    universe = read_stock_universe()
    display_symbols = universe.get("display_symbols", {})
    company_names = universe.get("company_names", {})
    metadata = []
    for symbol in symbols:
        normalized = symbol.strip().upper()
        fallback = f"BSE Scrip {normalized.removeprefix('BSE_')}" if normalized.startswith("BSE_") else normalized
        metadata.append({
            "symbol": normalized,
            "display_symbol": display_symbols.get(normalized, fallback),
            "company_name": company_names.get(normalized, ""),
            "exchange": "BSE" if normalized.startswith("BSE_") else "NSE",
        })
    return metadata


def annotate_stocks(frame: pd.DataFrame) -> pd.DataFrame:
    if frame.empty:
        return frame
    if "symbol" not in frame.columns:
        raise HTTPException(status_code=500, detail="Market data is missing its symbol field")
    metadata = stock_symbol_metadata(frame["symbol"].astype(str).tolist())
    labels = {item["symbol"]: item for item in metadata}
    result = frame.copy()
    normalized = result["symbol"].astype(str).str.upper()
    result["display_symbol"] = normalized.map({key: value["display_symbol"] for key, value in labels.items()})
    result["company_name"] = normalized.map({key: value["company_name"] for key, value in labels.items()})
    result["exchange"] = normalized.map({key: value["exchange"] for key, value in labels.items()})
    return result