from __future__ import annotations

import logging
from datetime import date
from io import BytesIO
from zipfile import BadZipFile, ZipFile

import pandas as pd
import requests
from src.market.instruments import is_company_equity, is_legacy_bse_equity

log = logging.getLogger(__name__)

BSE_UDIFF_URL = (
    "https://www.bseindia.com/download/BhavCopy/Equity/"
    "BhavCopy_BSE_CM_0_0_0_{yyyymmdd}_F_0000.CSV"
)
BSE_LEGACY_URL = "https://www.bseindia.com/download/BhavCopy/Equity/EQ{ddmmyy}_CSV.ZIP"
UDIFF_START_DATE = date(2024, 7, 8)


def _fetch_bhav(trading_date: date, session: requests.Session) -> pd.DataFrame | None:
    if trading_date < UDIFF_START_DATE:
        return _fetch_legacy_bhav(trading_date, session)
    url = BSE_UDIFF_URL.format(yyyymmdd=trading_date.strftime("%Y%m%d"))
    try:
        response = session.get(url, timeout=30)
        if response.status_code == 404:
            return None
        response.raise_for_status()
        frame = pd.read_csv(BytesIO(response.content), dtype={"FinInstrmId": str})
    except (requests.RequestException, ValueError, pd.errors.ParserError) as exc:
        log.warning("Could not read BSE bhavcopy for %s: %s", trading_date, exc)
        return None

    frame.columns = frame.columns.str.strip()
    required = {"TradDt", "FinInstrmTp", "FinInstrmId", "SctySrs", "ISIN", "FinInstrmNm",
                "OpnPric", "HghPric", "LwPric", "ClsPric", "TtlTradgVol"}
    if not required.issubset(frame.columns):
        log.warning("BSE bhavcopy for %s is missing required columns", trading_date)
        return None
    frame = frame[
        frame.apply(
            lambda row: is_company_equity(
                exchange="BSE",
                instrument_type=str(row["FinInstrmTp"]),
                series=str(row["SctySrs"]),
                isin=str(row["ISIN"]),
                instrument_name=str(row["FinInstrmNm"]),
            ),
            axis=1,
        )
    ].copy()
    frame["FinInstrmId"] = frame["FinInstrmId"].astype(str).str.strip()
    frame = frame[frame["FinInstrmId"].str.fullmatch(r"\d+")].copy()
    frame["Symbol"] = "BSE_" + frame["FinInstrmId"]
    frame = frame.rename(columns={
        "TradDt": "Date", "OpnPric": "Open", "HghPric": "High", "LwPric": "Low",
        "ClsPric": "Close", "TtlTradgVol": "Volume",
    })
    frame["Date"] = pd.to_datetime(frame["Date"], errors="coerce")
    for column in ("Open", "High", "Low", "Close", "Volume"):
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    frame = frame.dropna(subset=["Date", "Close"])
    return frame[["Symbol", "Open", "High", "Low", "Close", "Volume", "Date"]]


def _fetch_legacy_bhav(trading_date: date, session: requests.Session) -> pd.DataFrame | None:
    url = BSE_LEGACY_URL.format(ddmmyy=trading_date.strftime("%d%m%y"))
    try:
        response = session.get(url, timeout=30)
        if response.status_code == 404:
            return None
        response.raise_for_status()
        with ZipFile(BytesIO(response.content)) as archive:
            names = [name for name in archive.namelist() if name.lower().endswith(".csv")]
            if not names:
                return None
            with archive.open(names[0]) as csv_file:
                frame = pd.read_csv(csv_file, dtype={"SC_CODE": str})
    except (requests.RequestException, BadZipFile, OSError, ValueError, pd.errors.ParserError) as exc:
        log.warning("Could not read legacy BSE bhavcopy for %s: %s", trading_date, exc)
        return None
    frame.columns = frame.columns.str.strip()
    required = {"SC_CODE", "SC_NAME", "SC_GROUP", "SC_TYPE", "OPEN", "HIGH", "LOW", "CLOSE", "NO_OF_SHRS"}
    if not required.issubset(frame.columns):
        return None
    isin_column = "ISIN_CODE" if "ISIN_CODE" in frame.columns else "ISIN" if "ISIN" in frame.columns else None
    frame = frame[
        frame.apply(
            lambda row: is_legacy_bse_equity(
                security_type=str(row["SC_TYPE"]),
                series=str(row["SC_GROUP"]),
                name=str(row["SC_NAME"]),
                isin=str(row[isin_column]) if isin_column else "",
            ),
            axis=1,
        )
    ].copy()
    frame["SC_CODE"] = frame["SC_CODE"].astype(str).str.strip()
    frame = frame[frame["SC_CODE"].str.fullmatch(r"\d+")].copy()
    frame["Symbol"] = "BSE_" + frame["SC_CODE"]
    frame["Date"] = pd.Timestamp(trading_date)
    frame = frame.rename(columns={"OPEN": "Open", "HIGH": "High", "LOW": "Low", "CLOSE": "Close", "NO_OF_SHRS": "Volume"})
    for column in ("Open", "High", "Low", "Close", "Volume"):
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    return frame.dropna(subset=["Close"])[["Symbol", "Open", "High", "Low", "Close", "Volume", "Date"]]