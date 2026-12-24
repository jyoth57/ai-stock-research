from pathlib import Path

from src.core.settings import Settings


def test_persistent_storage_paths_are_configurable(tmp_path):
    configured = Settings(
        _env_file=None,
        raw_data_dir=tmp_path / "raw",
        duckdb_path=tmp_path / "quant.db",
        audit_duckdb_path=tmp_path / "audit.duckdb",
        market_ingestion_ledger_path=tmp_path / "cache" / "market.sqlite3",
        stock_universe_cache_path=tmp_path / "cache" / "universe.json",
    )

    assert configured.raw_data_dir == tmp_path / "raw"
    assert configured.duckdb_path == tmp_path / "quant.db"
    assert configured.audit_duckdb_path == tmp_path / "audit.duckdb"
    assert configured.market_ingestion_ledger_path == tmp_path / "cache" / "market.sqlite3"
    assert configured.stock_universe_cache_path == tmp_path / "cache" / "universe.json"


def test_local_persistent_path_defaults_are_unchanged():
    configured = Settings(_env_file=None)
    root = Path(__file__).resolve().parents[2]

    assert configured.raw_data_dir == root / "data" / "raw"
    assert configured.duckdb_path == root / "database" / "duckdb" / "quant.db"
    assert configured.audit_duckdb_path == root / "database" / "duckdb" / "audit.duckdb"
    assert configured.market_ingestion_ledger_path == root / "data" / "cache" / "market_ingestion.sqlite3"
    assert configured.stock_universe_cache_path == root / "data" / "cache" / "stock_universe.json"