from __future__ import annotations

import pandas as pd
import pytest

from src.api.routers.chat import _provider_error_code, _provider_error_hint, _rule_based
from src.api.services import stock_filter
from src.database import duckdb_store


class FakeResult:
    def df(self):
        return pd.DataFrame([
            {"symbol": "AAA", "sector": "IT", "date": "2026-12-18", "last_close": 110.0, "period_return_pct": 10.0}
        ])


class FakeConnection:
    def __init__(self):
        self.sql = ""
        self.params = []

    def execute(self, sql, params):
        self.sql = sql
        self.params = params
        return FakeResult()


class FakeStore:
    def __init__(self):
        self.connection = FakeConnection()

    def get_signals(self):
        return pd.DataFrame([
            {"symbol": "FORCEMOT", "sector": "Auto", "last_close": 25305.0,
             "pct_1d": 1.0, "pct_20d": 23.78, "rsi_14": 84.9,
             "rel_strength_5d": 2.87, "momentum_score": 35.0,
             "volume_spike": False, "volume_ratio": 1.0, "breakout": False}
        ])

    def get_symbols(self):
        return ["FORCEMOT", "AAA"]

    def get_ohlcv(self, symbol):
        return pd.DataFrame({
            "Date": pd.date_range("2025-01-01", periods=220),
            "Close": [100 + index * 0.1 for index in range(220)],
        })

    def get_signal_row(self, symbol):
        return self.get_signals().iloc[0].to_dict() if symbol == "FORCEMOT" else None

    def connect(self):
        return self.connection


@pytest.fixture(autouse=True)
def common_stock_universe(monkeypatch):
    monkeypatch.setattr(stock_filter, "current_stock_symbols", lambda: {"FORCEMOT", "AAA"})


def test_three_month_movers_uses_historical_period(monkeypatch):
    store = FakeStore()
    monkeypatch.setattr(duckdb_store, "get_store", lambda: store)

    result = _rule_based("Which stocks moved more than 8% in the last 3 months?")

    assert "last 3 months (63 trading sessions)" in result["answer"]
    assert "LAG(close, 63)" in store.connection.sql
    assert store.connection.params == [8.0]
    assert result["data"][0]["symbol"] == "AAA"


def test_force_motors_natural_name_resolves_to_nse_symbol(monkeypatch):
    monkeypatch.setattr(duckdb_store, "get_store", FakeStore)

    result = _rule_based("Analyze stock forcemotor")

    assert "FORCEMOT" in result["answer"]
    assert "RSI(14): 84.9" in result["answer"]


def test_rs_and_rsi_request_returns_relevant_metrics(monkeypatch):
    monkeypatch.setattr(duckdb_store, "get_store", FakeStore)

    result = _rule_based("check RS and RSI")

    assert "relative strength" in result["answer"]
    assert result["data"][0]["rel_strength_5d"] == 2.87
    assert result["data"][0]["rsi_14"] == 84.9


def test_analysis_without_symbol_asks_for_ticker_and_discloses_fundamentals_gap(monkeypatch):
    monkeypatch.setattr(duckdb_store, "get_store", FakeStore)

    result = _rule_based("Do technical and fundamental analysis and tell me buy or no buy and stage")

    assert "Which NSE ticker" in result["answer"]
    assert "fundamentals" in result["answer"]
    assert result["data"] == []


def test_missing_ticker_analysis_is_clarified_before_model_call(monkeypatch):
    from src.api.routers import chat as chat_router

    monkeypatch.setattr(duckdb_store, "get_store", FakeStore)
    monkeypatch.setattr(chat_router, "_llm_available", lambda: True)
    monkeypatch.setattr(chat_router, "_record_usage", lambda *args, **kwargs: None)

    result = chat_router.chat(chat_router.ChatRequest(
        question="Do technical and fundamental analysis and tell me buy or no buy and which stage",
        history=[],
    ))

    assert "Which NSE ticker" in result["answer"]
    assert result["usage"]["model"] == "ticker-clarification"


def test_followup_uses_previous_ticker_and_hides_internal_query(monkeypatch):
    from src.api.routers import chat as chat_router
    import src.ai.chat_engine as chat_engine

    received = []
    monkeypatch.setattr(duckdb_store, "get_store", FakeStore)
    monkeypatch.setattr(chat_router, "_llm_available", lambda: True)
    monkeypatch.setattr(chat_router, "_record_usage", lambda *args, **kwargs: None)

    class Engine:
        def ask(self, question, history):
            received.append(question)
            return {"answer": "Trend needs confirmation.", "data": [], "charts": [], "sql": "SELECT secret"}

    monkeypatch.setattr(chat_engine, "get_engine", Engine)
    result = chat_router.chat(chat_router.ChatRequest(
        question="Which stage is it in?",
        history=[{"role": "user", "content": "Tell me about Force Motors"}],
    ))

    assert "FORCEMOT" in received[0]
    assert "sql" not in result
    assert "Trend needs confirmation" in result["answer"]


def test_ticker_analysis_returns_stage_and_no_buy_when_fundamentals_missing(monkeypatch):
    class StockHistoryStore(FakeStore):
        def get_ohlcv(self, symbol):
            closes = [100 + index * 0.1 for index in range(220)]
            return pd.DataFrame({"Date": pd.date_range("2025-01-01", periods=220), "Close": closes})

    monkeypatch.setattr(duckdb_store, "get_store", StockHistoryStore)

    result = _rule_based("Analyze FORCEMOT: technical and fundamental analysis, buy or no buy, and Weinstein stage")

    assert "Weinstein stage estimate" in result["answer"]
    assert "Fundamentals" in result["answer"]
    assert "No buy call" in result["answer"]
    assert result["data"][0]["stage"].startswith("Stage 2")


def test_provider_failure_uses_relevant_fallback_and_updates_status(monkeypatch):
    from fastapi.testclient import TestClient
    from src.api.main import app
    from src.api.routers import chat as chat_router
    import src.ai.chat_engine as chat_engine

    monkeypatch.setattr(chat_router, "_llm_available", lambda: True)
    monkeypatch.setattr(chat_router, "_MODEL_RUNTIME_ERROR", None)
    monkeypatch.setattr(chat_router, "_record_usage", lambda *args, **kwargs: None)
    monkeypatch.setattr(chat_engine, "get_engine", lambda: type("Engine", (), {
        "ask": lambda self, question, history: {
            "answer": "⚠️ LLM error: watsonx call failed: 502 Bad Gateway",
            "data": [], "charts": [], "sql": None,
        }
    })())
    monkeypatch.setattr(duckdb_store, "get_store", FakeStore)
    client = TestClient(app)

    response = client.post("/api/chat", json={
        "question": "Analyze FORCEMOT: technical and fundamental analysis, buy or no buy, and Weinstein stage",
        "history": [],
    })

    assert response.status_code == 200
    assert "watsonx request failed (http_502)" in response.json()["answer"]
    assert "FORCEMOT" in response.json()["answer"]
    assert "Weinstein stage estimate" in response.json()["answer"]
    assert client.get("/api/chat/status").json()["mode"] == "model_error"
    assert client.get("/api/chat/status").json()["last_error_code"] == "http_502"


def test_provider_error_code_hides_response_details():
    assert _provider_error_code("watsonx call failed: 502 Bad Gateway") == "http_502"
    assert _provider_error_code("ConnectError: internal host cannot be reached") == "connection_error"
    code = _provider_error_code('{"code":"model_not_supported","message":"model was not found"}')
    assert code == "model_not_available"
    assert "select an enabled model ID" in _provider_error_hint(code)


def test_greeting_fallback_does_not_return_market_summary(monkeypatch):
    monkeypatch.setattr(duckdb_store, "get_store", FakeStore)

    result = _rule_based("hello")

    assert "Hello!" in result["answer"]
    assert result["data"] == []