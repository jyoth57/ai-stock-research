from __future__ import annotations

from src.ai.usage_store import get_usage, record_usage


def test_usage_records_persist_and_aggregate_in_duckdb(tmp_path):
    audit_path = tmp_path / "audit.duckdb"
    record_usage(
        {
            "provider": "watsonx",
            "model": "ibm/granite-test",
            "input_tokens": 120,
            "output_tokens": 45,
            "total_tokens": 165,
            "input_cost_usd": 0.00012,
            "output_cost_usd": 0.00009,
            "total_cost_usd": 0.00021,
            "usage_source": "provider",
        },
        status="success",
        duration_ms=850,
        path=audit_path,
    )

    usage = get_usage(days=30, path=audit_path)

    assert usage["summary"]["requests"] == 1
    assert usage["summary"]["total_tokens"] == 165
    assert usage["summary"]["total_cost_usd"] == 0.00021
    assert usage["models"][0]["model"] == "ibm/granite-test"
    assert usage["records"][0]["status"] == "success"