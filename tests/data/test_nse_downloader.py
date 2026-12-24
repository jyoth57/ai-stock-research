from __future__ import annotations

from datetime import date
from io import BytesIO
from zipfile import ZipFile

import pandas as pd

from src.ingestion.nse_downloader import _fetch_bhav, _fetch_historical_bhav, _udiff_bhav_url
from src.ingestion.bse_downloader import _fetch_bhav as fetch_bse_bhav
from src.ingestion import market_downloader


class StubResponse:
    status_code = 200

    def __init__(self, content: bytes):
        self.content = content

    def raise_for_status(self):
        return None


class StubSession:
    def __init__(self, response: StubResponse):
        self.response = response
        self.url = None

    def get(self, url: str, timeout: int):
        self.url = url
        return self.response


def test_fetch_bhav_parses_nse_udiff_and_filters_eq_stocks():
    trading_date = date(2026, 12, 18)
    rows = pd.DataFrame(
        [
            {
                "TradDt": "2026-12-18",
                "FinInstrmTp": "STK",
                "TckrSymb": "RELIANCE",
                "SctySrs": "EQ",
                "ISIN": "INE002A01018",
                "FinInstrmNm": "Reliance Industries Limited",
                "OpnPric": 1247.9,
                "HghPric": 1261.0,
                "LwPric": 1239.2,
                "ClsPric": 1246.0,
                "TtlTradgVol": 14151721,
            },
            {
                "TradDt": "2026-12-18",
                "FinInstrmTp": "STK",
                "TckrSymb": "PREF",
                "SctySrs": "BE",
                "ISIN": "INE999A01010",
                "FinInstrmNm": "Preference instrument",
                "OpnPric": 10.0,
                "HghPric": 11.0,
                "LwPric": 9.0,
                "ClsPric": 10.5,
                "TtlTradgVol": 100,
            },
            {
                "TradDt": "2026-12-18",
                "FinInstrmTp": "STK",
                "TckrSymb": "GOLDBEES",
                "SctySrs": "EQ",
                "ISIN": "INF204KB17I5",
                "FinInstrmNm": "Nippon India ETF Gold BeES",
                "OpnPric": 100.0,
                "HghPric": 101.0,
                "LwPric": 99.0,
                "ClsPric": 100.5,
                "TtlTradgVol": 1000,
            },
        ]
    )
    archive_bytes = BytesIO()
    with ZipFile(archive_bytes, "w") as archive:
        archive.writestr("bhavcopy.csv", rows.to_csv(index=False))
    session = StubSession(StubResponse(archive_bytes.getvalue()))

    result = _fetch_bhav(trading_date, session)

    assert session.url == _udiff_bhav_url(trading_date)
    assert result is not None
    assert result["Symbol"].tolist() == ["RELIANCE"]
    assert result.iloc[0][["Open", "High", "Low", "Close", "Volume"]].tolist() == [
        1247.9,
        1261.0,
        1239.2,
        1246.0,
        14151721,
    ]


def test_fetch_bse_bhav_uses_exchange_qualified_scrip_code():
    rows = pd.DataFrame([
        {"TradDt": "2025-01-03", "FinInstrmTp": "STK", "FinInstrmId": "500002",
         "ISIN": "INE117A01022", "SctySrs": "A", "FinInstrmNm": "ABB India Limited",
         "OpnPric": 100, "HghPric": 110, "LwPric": 95, "ClsPric": 105, "TtlTradgVol": 10},
        {"TradDt": "2025-01-03", "FinInstrmTp": "STK", "FinInstrmId": "533244",
         "ISIN": "INF109KC1NT3", "SctySrs": "E", "FinInstrmNm": "ICICI Gold ETF",
         "OpnPric": 100, "HghPric": 110, "LwPric": 95, "ClsPric": 105, "TtlTradgVol": 10},
        {"TradDt": "2025-01-03", "FinInstrmTp": "FUT", "FinInstrmId": "500003",
         "ISIN": "INE003A01010", "SctySrs": "A", "FinInstrmNm": "Not a cash equity",
         "OpnPric": 100, "HghPric": 110, "LwPric": 95, "ClsPric": 105, "TtlTradgVol": 10},
    ])
    session = StubSession(StubResponse(rows.to_csv(index=False).encode()))

    result = fetch_bse_bhav(date(2025, 1, 3), session)

    assert result is not None
    assert result["Symbol"].tolist() == ["BSE_500002"]
    assert result["Close"].tolist() == [105]
    assert "BhavCopy_BSE_CM_0_0_0_20250103_F_0000.CSV" in session.url


def test_fetch_bse_legacy_archive_keeps_equities_and_scrip_code():
    rows = pd.DataFrame([
        {"SC_CODE": "500002", "SC_NAME": "ABB LTD.", "SC_GROUP": "A", "SC_TYPE": "Q", "OPEN": 100, "HIGH": 110,
         "LOW": 95, "CLOSE": 105, "NO_OF_SHRS": 10},
        {"SC_CODE": "533244", "SC_NAME": "ICICI GOLD ETF", "SC_GROUP": "E", "SC_TYPE": "Q", "OPEN": 100, "HIGH": 110,
         "LOW": 95, "CLOSE": 105, "NO_OF_SHRS": 10},
        {"SC_CODE": "500003", "SC_NAME": "DEBT SECURITY", "SC_GROUP": "G", "SC_TYPE": "Q", "OPEN": 100, "HIGH": 110,
         "LOW": 95, "CLOSE": 105, "NO_OF_SHRS": 10},
        {"SC_CODE": "500004", "SC_NAME": "NOT A CASH EQUITY", "SC_GROUP": "B", "SC_TYPE": "D", "OPEN": 100, "HIGH": 110,
         "LOW": 95, "CLOSE": 105, "NO_OF_SHRS": 10},
    ])
    content = BytesIO()
    with ZipFile(content, "w") as archive:
        archive.writestr("EQ030123.CSV", rows.to_csv(index=False))
    session = StubSession(StubResponse(content.getvalue()))

    result = fetch_bse_bhav(date(2023, 1, 3), session)

    assert result is not None
    assert result["Symbol"].tolist() == ["BSE_500002"]
    assert result.iloc[0]["Date"] == pd.Timestamp("2023-01-03")


def test_fetch_historical_nse_archive_filters_equity_series():
    rows = pd.DataFrame([
        {"SYMBOL": "RELIANCE", "SERIES": "EQ", "OPEN": 100, "HIGH": 110,
         "LOW": 95, "CLOSE": 105, "TOTTRDQTY": 10},
        {"SYMBOL": "PREF", "SERIES": "BE", "OPEN": 100, "HIGH": 110,
         "LOW": 95, "CLOSE": 105, "TOTTRDQTY": 10},
    ])
    content = BytesIO()
    with ZipFile(content, "w") as archive:
        archive.writestr("cm03JAN2012bhav.csv", rows.to_csv(index=False))
    session = StubSession(StubResponse(content.getvalue()))

    result = _fetch_historical_bhav(date(2012, 1, 3), session)

    assert result is not None
    assert result["Symbol"].tolist() == ["RELIANCE"]
    assert result.iloc[0]["Date"] == pd.Timestamp("2012-01-03")


def test_incremental_download_skips_verified_days_and_records_coverage(tmp_path, monkeypatch):
    calls = []

    def fetch(trading_date, session):
        calls.append(trading_date)
        return pd.DataFrame([{"Symbol": "BSE_500002", "Date": pd.Timestamp(trading_date),
                              "Open": 100, "High": 110, "Low": 95, "Close": 105, "Volume": 10}])

    monkeypatch.setattr(market_downloader.bse_downloader, "_fetch_bhav", fetch)
    monkeypatch.setattr(market_downloader.time, "sleep", lambda seconds: None)
    raw_dir = tmp_path / "raw"
    ledger_path = tmp_path / "coverage.sqlite"

    first = market_downloader.download_exchange("BSE", "2025-01-03", "2025-01-03", raw_dir=raw_dir, ledger_path=ledger_path)
    second = market_downloader.download_exchange("BSE", "2025-01-03", "2025-01-03", raw_dir=raw_dir, ledger_path=ledger_path)
    coverage = market_downloader.coverage_summary(ledger_path)

    assert len(calls) == 1
    assert first["inserted"] == 1
    assert second["skipped_days"] == 1
    assert coverage["assets"][0]["symbol"] == "BSE_500002"
    assert coverage["assets"][0]["first_date"] == "2025-01-03"
    assert coverage["assets"][0]["candle_count"] == 1
    assert (raw_dir / "BSE_500002.parquet").exists()

    refreshed = market_downloader.download_exchange(
        "BSE", "2025-01-03", "2025-01-03", raw_dir=raw_dir, ledger_path=ledger_path,
        refresh_recent_sessions=1,
    )
    assert len(calls) == 2
    assert refreshed["inserted"] == 0
    assert refreshed["updated"] == 0


def test_existing_candles_are_updated_without_losing_history(tmp_path):
    ledger = market_downloader.open_ledger(tmp_path / "coverage.sqlite")
    old = pd.DataFrame([
        {"Date": pd.Timestamp("2025-01-02"), "Open": 90, "High": 100, "Low": 85, "Close": 95, "Volume": 10},
        {"Date": pd.Timestamp("2025-01-03"), "Open": 100, "High": 110, "Low": 95, "Close": 105, "Volume": 10},
    ])
    revised = old.iloc[[1]].copy()
    revised.loc[:, "Close"] = 106

    assert market_downloader._upsert_symbol("BSE", "BSE_500002", old, tmp_path / "raw", ledger) == (2, 0)
    assert market_downloader._upsert_symbol("BSE", "BSE_500002", revised, tmp_path / "raw", ledger) == (0, 1)
    assert market_downloader._upsert_symbol("BSE", "BSE_500002", revised, tmp_path / "raw", ledger) == (0, 0)
    stored = pd.read_parquet(tmp_path / "raw" / "BSE_500002.parquet")
    ledger.close()

    assert len(stored) == 2
    assert stored.loc[pd.Timestamp("2025-01-02"), "Close"] == 95
    assert stored.loc[pd.Timestamp("2025-01-03"), "Close"] == 106


def test_inventory_reports_existing_history_without_downloading(tmp_path):
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    pd.DataFrame({"Date": pd.to_datetime(["2010-01-01", "2025-01-03"]), "Close": [10, 105]}).set_index("Date").to_parquet(raw_dir / "RELIANCE.parquet")
    ledger_path = tmp_path / "coverage.sqlite"

    result = market_downloader.inventory_existing(raw_dir, ledger_path)
    coverage = market_downloader.coverage_summary(ledger_path)

    assert result == {"inventoried": 1, "unreadable": 0}
    assert coverage["assets"][0]["exchange"] == "NSE"
    assert coverage["assets"][0]["first_date"] == "2010-01-01"
    assert coverage["assets"][0]["last_date"] == "2025-01-03"
    assert coverage["assets"][0]["candle_count"] == 2


def test_selected_existing_symbols_skip_dates_without_an_archive_ledger(tmp_path, monkeypatch):
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    existing = pd.DataFrame({"Date": pd.to_datetime(["2025-01-03"]), "Open": [1], "High": [2],
                             "Low": [1], "Close": [2], "Volume": [10]}).set_index("Date")
    existing.to_parquet(raw_dir / "RELIANCE.parquet")
    existing.to_parquet(raw_dir / "TCS.parquet")
    calls = []
    monkeypatch.setattr(market_downloader.nse_downloader, "_fetch_bhav", lambda *args: calls.append(args))

    result = market_downloader.download_exchange(
        "NSE", "2025-01-03", "2025-01-03", symbols=["RELIANCE", "TCS"], raw_dir=raw_dir,
        ledger_path=tmp_path / "coverage.sqlite",
    )

    assert calls == []
    assert result["skipped_days"] == 1


def test_weekly_output_is_created_from_existing_daily_data_without_refetch(tmp_path, monkeypatch):
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    daily = pd.DataFrame({"Date": pd.to_datetime(["2025-01-03"]), "Open": [1], "High": [2],
                          "Low": [1], "Close": [2], "Volume": [10]}).set_index("Date")
    daily.to_parquet(raw_dir / "RELIANCE.parquet")
    monkeypatch.setattr(market_downloader.nse_downloader, "_fetch_bhav", lambda *args: None)

    market_downloader.download_exchange(
        "NSE", "2025-01-03", "2025-01-03", symbols=["RELIANCE"], interval="1w", raw_dir=raw_dir,
        ledger_path=tmp_path / "coverage.sqlite",
    )

    assert (tmp_path / "weekly" / "RELIANCE.parquet").exists()
    assert len(pd.read_parquet(raw_dir / "RELIANCE.parquet")) == 1


def test_upsert_preserves_existing_parquet_with_date_column(tmp_path):
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    existing = pd.DataFrame({"Date": pd.to_datetime(["2025-01-02"]), "Open": [1], "High": [2],
                             "Low": [1], "Close": [2], "Volume": [10]})
    existing.to_parquet(raw_dir / "RELIANCE.parquet", index=False)
    incoming = pd.DataFrame({"Date": pd.to_datetime(["2025-01-03"]), "Open": [2], "High": [3],
                             "Low": [1], "Close": [3], "Volume": [12]})
    connection = market_downloader.open_ledger(tmp_path / "coverage.sqlite")

    assert market_downloader._upsert_symbol("NSE", "RELIANCE", incoming, raw_dir, connection) == (1, 0)
    connection.close()
    stored = pd.read_parquet(raw_dir / "RELIANCE.parquet")
    assert stored.index.tolist() == [pd.Timestamp("2025-01-02"), pd.Timestamp("2025-01-03")]