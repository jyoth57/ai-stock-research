from __future__ import annotations

from datetime import date

import pandas as pd

from src.ingestion.stock_universe import _bse_symbols, is_company_equity


def test_nse_equity_classification_excludes_etf_and_non_equity_series():
    assert is_company_equity(
        exchange="NSE",
        instrument_type="STK",
        series="EQ",
        isin="INE002A01018",
        instrument_name="Reliable Industries Limited",
    )
    assert not is_company_equity(
        exchange="NSE",
        instrument_type="STK",
        series="EQ",
        isin="INF109KC1NT3",
        instrument_name="Gold ETF",
    )
    assert not is_company_equity(
        exchange="NSE",
        instrument_type="FUT",
        series="EQ",
        isin="INE002A01018",
        instrument_name="Reliable Industries Limited",
    )
    assert not is_company_equity(
        exchange="NSE",
        instrument_type="STK",
        series="BE",
        isin="INE002A01018",
        instrument_name="Reliable Industries Limited",
    )


def test_bse_classification_keeps_equity_groups_and_excludes_funds_debt_and_trusts():
    common = {
        "exchange": "BSE",
        "instrument_type": "STK",
        "isin": "INE117A01022",
        "instrument_name": "Example Industries Limited",
    }
    assert is_company_equity(series="A", **common)
    assert is_company_equity(series="XT", **common)
    assert is_company_equity(series="M", **common)

    assert not is_company_equity(series="B", **{**common, "isin": "INF109KC1NT3", "instrument_name": "Gold ETF"})
    assert not is_company_equity(series="F", **{**common, "instrument_name": "UPPCL-9.95%-31-3-27-PVT"})
    assert not is_company_equity(series="IF", **{**common, "instrument_name": "Infrastructure Trust"})
    assert not is_company_equity(series="G", **{**common, "isin": "IN0020110055", "instrument_name": "Government Security"})


def test_bse_universe_keeps_storage_id_and_adds_official_display_labels():
    frame = pd.DataFrame([
        {"FinInstrmTp": "STK", "FinInstrmId": "516082", "TckrSymb": "NRAIL", "SctySrs": "B",
         "ISIN": "INE740D01017", "FinInstrmNm": "N.R.AGARWAL INDUSTRIES LTD."},
        {"FinInstrmTp": "STK", "FinInstrmId": "533244", "TckrSymb": "GOLDIETF", "SctySrs": "E",
         "ISIN": "INF109KC1NT3", "FinInstrmNm": "Gold ETF"},
    ])

    class Response:
        status_code = 200
        content = frame.to_csv(index=False).encode()

        @staticmethod
        def raise_for_status():
            return None

    class Session:
        @staticmethod
        def get(*args, **kwargs):
            return Response()

    symbols, display_symbols, company_names = _bse_symbols(date(2026, 12, 24), Session())

    assert symbols == {"BSE_516082"}
    assert display_symbols == {"BSE_516082": "NRAIL"}
    assert company_names == {"BSE_516082": "N.R.AGARWAL INDUSTRIES LTD."}