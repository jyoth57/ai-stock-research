from __future__ import annotations

import pandas as pd
import pytest

from src.database.duckdb_store import DuckDBStore, _COMPUTE_SIGNALS_SQL, _LOAD_OHLCV_SQL


def test_breakout_signal_uses_prior_20_closes_and_returns_level_and_date(tmp_path):
    store = DuckDBStore(db_path=tmp_path / "test.duckdb", read_only=False)
    try:
        con = store.connect()
        con.execute("CREATE TABLE ohlcv (symbol VARCHAR, date DATE, close DOUBLE, volume BIGINT)")
        closes = [200.0, *[float(value) for value in range(100, 120)], 120.0]
        volumes = [10_000, *([1_000] * 20), 2_000]
        candles = [
            ("TEST", f"2026-01-{index + 1:02d}", close, volume)
            for index, (close, volume) in enumerate(zip(closes, volumes))
        ]
        con.executemany("INSERT INTO ohlcv VALUES (?, ?, ?, ?)", candles)
        con.execute(_COMPUTE_SIGNALS_SQL)

        signal = con.execute(
            "SELECT as_of, last_close, breakout_level, breakout, volume_ratio "
            "FROM signals WHERE symbol = 'TEST'"
        ).fetchone()
        context = store.get_breakout_context(["TEST"]).iloc[0]

        assert signal == (pd.Timestamp("2026-01-22").date(), 120.0, 119.0, True, 2.0)
        assert pd.Timestamp(context["as_of"]).date() == pd.Timestamp("2026-01-22").date()
        assert context["last_close"] == 120.0
        assert context["breakout_level"] == 119.0
        assert context["volume_ratio"] == 2.0
    finally:
        store.close()


def test_load_ohlcv_removes_exact_duplicate_candles(tmp_path):
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    candles = pd.DataFrame(
        {
            "Date": ["2026-01-02", "2026-01-02", "2026-01-05"],
            "Open": [100.0, 100.0, 102.0],
            "High": [105.0, 105.0, 108.0],
            "Low": [99.0, 99.0, 101.0],
            "Close": [104.0, 104.0, 107.0],
            "Volume": [1000, 1000, 1200],
        }
    )
    candles.to_parquet(raw_dir / "TEST.parquet", index=False)

    store = DuckDBStore(
        db_path=tmp_path / "test.duckdb",
        raw_dir=raw_dir,
        read_only=False,
    )
    try:
        glob = str(raw_dir / "*.parquet").replace("\\", "/")
        con = store.connect()
        con.execute(_LOAD_OHLCV_SQL.format(glob=glob))

        assert con.execute("SELECT COUNT(*) FROM ohlcv").fetchone()[0] == 2
        assert con.execute(
            "SELECT COUNT(*) FROM "
            "(SELECT symbol, date FROM ohlcv GROUP BY symbol, date HAVING COUNT(*) > 1)"
        ).fetchone()[0] == 0
    finally:
        store.close()


def test_sector_data_includes_unmapped_signals(tmp_path):
    store = DuckDBStore(db_path=tmp_path / "test.duckdb", read_only=False)
    try:
        con = store.connect()
        con.execute("CREATE TABLE signals (symbol VARCHAR, pct_1d DOUBLE)")
        con.execute("CREATE TABLE sector_map (symbol VARCHAR, sector VARCHAR)")
        con.execute("INSERT INTO signals VALUES ('AAA', 1.0), ('BBB', -1.0), ('CCC', 2.0)")
        con.execute("INSERT INTO sector_map VALUES ('AAA', 'IT'), ('BBB', 'IT')")

        result = store.get_sector_data().set_index("name")

        assert result.loc["IT", "size"] == 2
        assert result.loc["IT", "avg_pct"] == 0.0
        assert result.loc["Other", "size"] == 1
        assert result.loc["Other", "avg_pct"] == 2.0
    finally:
        store.close()


def test_research_queries_reject_writes_and_multiple_statements(tmp_path):
    store = DuckDBStore(db_path=tmp_path / "test.duckdb", read_only=False)
    try:
        store.connect().execute("CREATE TABLE signals (symbol VARCHAR)")
        assert store.execute_sql("WITH selected AS (SELECT 1 AS value) SELECT * FROM selected").iloc[0, 0] == 1
        for query in ("DROP TABLE signals", "SELECT 1; DROP TABLE signals", "SELECT 1; SELECT 2"):
            with pytest.raises(ValueError):
                store.execute_sql(query)
        assert store.connect().execute("SELECT COUNT(*) FROM signals").fetchone()[0] == 0
    finally:
        store.close()


def test_get_data_as_of_returns_latest_stored_session(tmp_path):
    store = DuckDBStore(db_path=tmp_path / "test.duckdb", read_only=False)
    try:
        store.connect().execute("CREATE TABLE ohlcv (date DATE)")
        store.connect().execute("INSERT INTO ohlcv VALUES ('2026-12-18'), ('2026-12-17')")

        assert store.get_data_as_of() == "2026-12-18"

        store.connect().execute("DELETE FROM ohlcv")
        assert store.get_data_as_of() is None
    finally:
        store.close()