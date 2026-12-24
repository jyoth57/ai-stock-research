from __future__ import annotations

import json

import pandas as pd

from src.ai.chat_engine import ChatEngine


class FakeStore:
    def __init__(self):
        self.executed_sql = None

    def get_symbols(self):
        return ["FORCEMOT", "TCS"]

    def get_signals(self):
        return pd.DataFrame([{
            "symbol": "FORCEMOT", "pct_1d": 1.0, "volume_spike": False,
            "breakout": False,
        }])

    def execute_sql(self, sql):
        self.executed_sql = sql
        if "FORCEMOT" in sql:
            return pd.DataFrame([{"symbol": "FORCEMOT", "last_close": 25305.0}])
        return pd.DataFrame()


class FakeLLM:
    def __init__(self):
        self.calls = []

    def chat_with_usage(self, messages, temperature=0.0):
        self.calls.append(messages)
        if len(self.calls) == 1:
            reply = "```sql\nSELECT symbol, last_close FROM signals WHERE symbol = 'FORCEMOTOR'\n```"
        else:
            reply = "FORCEMOT is at ₹25,305 in the latest available data. Fundamentals are unavailable, so no buy call is supported."
        return (
            reply,
            {"provider": "fake", "model": "test", "input_tokens": 1,
             "output_tokens": 1, "total_tokens": 2, "input_cost_usd": 0.0,
             "output_cost_usd": 0.0, "total_cost_usd": 0.0,
             "usage_source": "provider", "cost_status": "configured"},
        )


def test_generated_force_motor_query_is_normalized_and_returns_rows():
    engine = object.__new__(ChatEngine)
    engine._store = FakeStore()
    engine._llm = FakeLLM()

    result = engine._ask_inner("help me check about forcemotor stock", [])

    assert "FORCEMOTOR" not in engine._store.executed_sql
    assert "FORCEMOT" in engine._store.executed_sql
    assert result["data"] == [{"symbol": "FORCEMOT", "last_close": 25305.0}]
    assert "FORCEMOTOR → FORCEMOT" in result["answer"]
    assert "```" not in result["answer"]
    assert "SELECT" not in result["answer"]
    assert len(engine._llm.calls) == 2


def test_successful_empty_query_is_reported_as_empty():
    engine = object.__new__(ChatEngine)
    engine._store = FakeStore()
    engine._store.execute_sql = lambda sql: pd.DataFrame()
    engine._llm = FakeLLM()

    result = engine._ask_inner("show ticker metrics", [])

    assert result["data"] == []
    assert "no rows matched" in result["answer"]
    assert len(engine._llm.calls) == 1


def test_stock_overview_interprets_dated_evidence_and_conversation():
    class StockStore(FakeStore):
        def get_signal_row(self, symbol):
            return {"symbol": symbol, "rsi_14": 72.0, "continuation_prob": 14.0, "atr_pct": 3.9}

        def get_ohlcv(self, symbol):
            return pd.DataFrame({
                "Date": pd.date_range(end="2026-12-18", periods=220),
                "Close": [100 + index for index in range(220)],
            })

    engine = object.__new__(ChatEngine)
    engine._store = StockStore()
    engine._llm = FakeLLM()
    history = [{"role": "user", "content": "Tell me about Force Motors"}]

    result = engine._ask_inner("Tell me more about forcemotor stock", history)

    context = json.loads(engine._llm.calls[1][1]["content"])
    assert context["market_as_of"].startswith("2026-12-18")
    assert context["latest_technical_signals"]["rsi_14"] == 72.0
    assert "continuation_prob" not in context["latest_technical_signals"]
    assert "atr_pct" not in context["latest_technical_signals"]
    assert "roughly 30 weeks" in context["evidence_notes"]
    assert context["technical_stage_estimate"]["stage"].startswith("Stage 2")
    assert context["fundamental_data_available"] is False
    assert context["recent_conversation_for_context_only"] == history
    assert result["usage"]["total_tokens"] == 4
    assert result["sql"] is None


def test_code_only_interpretation_falls_back_to_plain_language():
    class CodeOnlyLLM(FakeLLM):
        def chat_with_usage(self, messages, temperature=0.0):
            reply, usage = super().chat_with_usage(messages, temperature)
            return ("```sql\nSELECT * FROM signals\n```" if len(self.calls) == 2 else reply), usage

    engine = object.__new__(ChatEngine)
    engine._store = FakeStore()
    engine._llm = CodeOnlyLLM()

    result = engine._ask_inner("Tell me more about forcemotor stock", [])

    assert "FORCEMOT" in result["answer"]
    assert "Fundamentals are unavailable" in result["answer"]
    assert "SELECT" not in result["answer"]


def test_chart_does_not_repeat_the_same_stock_for_multiple_dates():
    engine = object.__new__(ChatEngine)
    rows = pd.DataFrame([
        {"symbol": "FORCEMOT", "last_close": 25305.0},
        {"symbol": "FORCEMOT", "last_close": 25305.0},
    ])

    assert engine._df_to_chart_spec(rows, "Tell me about Force Motors") == []


def test_chart_still_supports_comparing_distinct_stocks():
    engine = object.__new__(ChatEngine)
    rows = pd.DataFrame([
        {"symbol": "FORCEMOT", "last_close": 25305.0},
        {"symbol": "TCS", "last_close": 4000.0},
    ])

    assert len(engine._df_to_chart_spec(rows, "Compare stocks")) == 1