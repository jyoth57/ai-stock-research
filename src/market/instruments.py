from __future__ import annotations

import re

NON_STOCK_NAME = re.compile(
    r"\b(?:ETF|MUTUAL FUND|DEBENTURE|NCD|NON[- ]CONVERTIBLE|BOND|"
    r"SOVEREIGN GOLD|GOVERNMENT OF INDIA|TREASURY BILL|INVIT|REIT|WARRANT)\b",
    re.I,
)
BSE_COMMON_EQUITY_SERIES = frozenset({"A", "B", "T", "X", "XT", "Z", "ZP", "P", "M", "MT", "MS", "TS", "S", "ST"})


def is_company_equity(
    *,
    exchange: str,
    instrument_type: str,
    series: str,
    isin: str,
    instrument_name: str,
) -> bool:
    if instrument_type.strip().upper() != "STK":
        return False
    if not isin.strip().upper().startswith("INE"):
        return False
    if NON_STOCK_NAME.search(instrument_name.strip()):
        return False
    if exchange.upper() == "NSE":
        return series.strip().upper() == "EQ"
    if exchange.upper() == "BSE":
        return series.strip().upper() in BSE_COMMON_EQUITY_SERIES
    return False


def is_legacy_bse_equity(*, security_type: str, series: str, name: str, isin: str = "") -> bool:
    if security_type.strip().upper() != "Q":
        return False
    if series.strip().upper() not in BSE_COMMON_EQUITY_SERIES:
        return False
    if isin and not isin.strip().upper().startswith("INE"):
        return False
    return not bool(NON_STOCK_NAME.search(name.strip()))