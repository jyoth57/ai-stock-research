from datetime import datetime

from src.api.routers import downloader
from src.ingestion import market_downloader


def test_download_worker_uses_separate_exchange_scopes(monkeypatch):
    calls = []
    monkeypatch.setattr(market_downloader, "inventory_existing", lambda: None)

    def download_exchange(**kwargs):
        calls.append(kwargs)
        kwargs["on_progress"](1, 1, "2025-01-03")
        return {"symbols_saved": 1, "inserted": 1, "updated": 0, "unavailable_days": 0, "cancelled": False}

    monkeypatch.setattr(market_downloader, "download_exchange", download_exchange)
    monkeypatch.setattr(downloader, "_state", {"cancelled": False, "symbols_saved": 0, "inserted_rows": 0,
                                             "updated_rows": 0, "unavailable_days": 0, "skipped_days": 0,
                                             "unavailable_dates": []})
    request = downloader.DownloadRequest(
        exchanges=["NSE", "BSE"], universes=["large_cap", "mid_cap"],
        start="2025-01-03", end="2025-01-03", rebuild_db=False,
    )

    downloader._run_download(request)

    assert [call["exchange"] for call in calls] == ["NSE", "BSE"]
    assert len(calls[0]["symbols"]) == len(set(downloader.NIFTY_50 + downloader.NIFTY_NEXT_50))
    assert calls[1]["symbols"] is None
    assert downloader._state["inserted_rows"] == 2
    assert downloader._state["status"] == "done"


def test_scheduler_catches_up_once_per_market_day(tmp_path, monkeypatch):
    ledger_path = tmp_path / "ledger.sqlite"
    original_open = market_downloader.open_ledger
    monkeypatch.setattr(market_downloader, "open_ledger", lambda: original_open(ledger_path))
    request = downloader.DownloadRequest(exchanges=["NSE", "BSE"], universes=["all"], start="2026-01-01")
    with original_open(ledger_path) as connection:
        connection.execute("INSERT INTO download_schedule (id, config_json) VALUES (1, ?)", (request.model_dump_json(),))
        connection.executemany("INSERT INTO archive_coverage VALUES (?, ?, '*', ?)", [
            ("NSE", "2026-12-16", "now"), ("BSE", "2026-12-17", "now"),
        ])
    launched = []
    monkeypatch.setattr(downloader, "_start_download", lambda req, save_schedule: launched.append(req))

    now = datetime(2026, 12, 20, 20, 0, tzinfo=downloader.INDIA_TIME)
    assert downloader.run_scheduled_update(now) is True
    assert downloader.run_scheduled_update(now) is False
    assert launched[0].start == "2026-12-09"
    assert launched[0].end == "2026-12-18"
    assert launched[0].interval == "1d"


def test_saved_schedule_can_be_disabled_without_a_download(tmp_path, monkeypatch):
    ledger_path = tmp_path / "ledger.sqlite"
    original_open = market_downloader.open_ledger
    monkeypatch.setattr(market_downloader, "open_ledger", lambda: original_open(ledger_path))
    request = downloader.DownloadRequest(exchanges=["NSE", "BSE"], universes=["all"], start="2026-01-01")
    with original_open(ledger_path) as connection:
        connection.execute("INSERT INTO download_schedule (id, config_json) VALUES (1, ?)", (request.model_dump_json(),))

    status = downloader.update_schedule(downloader.ScheduleRequest(enabled=False))

    assert status["enabled"] is False
    assert status["exchanges"] == ["NSE", "BSE"]
    assert downloader.run_scheduled_update(datetime(2026, 12, 20, 20, 0, tzinfo=downloader.INDIA_TIME)) is False