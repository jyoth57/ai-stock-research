from __future__ import annotations

from src.ai.llm.client import LLMClient
from src.ai.llm.watsonx_client import _extract_usage
from src.core.settings import settings


def test_watsonx_usage_maps_provider_token_fields():
    usage = _extract_usage({
        "usage": {
            "input_token_count": 110,
            "output_token_count": 24,
            "total_tokens": 134,
        }
    })

    assert usage == {"input_tokens": 110, "output_tokens": 24, "total_tokens": 134}


def test_usage_estimates_cost_only_when_rates_are_configured(monkeypatch):
    client = object.__new__(LLMClient)
    client._provider = "watsonx"
    client._model = "ibm/granite-test"
    client.count_tokens = lambda text: len(text.split())
    monkeypatch.setattr(settings, "llm_input_cost_per_1m_usd", 2.0)
    monkeypatch.setattr(settings, "llm_output_cost_per_1m_usd", 4.0)

    usage = client._build_usage(
        [{"role": "user", "content": "one two three"}],
        "four five",
        {"input_tokens": 100, "output_tokens": 20, "total_tokens": 120},
    )

    assert usage["model"] == "ibm/granite-test"
    assert usage["total_tokens"] == 120
    assert usage["total_cost_usd"] == 0.00028
    assert usage["usage_source"] == "provider"