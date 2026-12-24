from __future__ import annotations

from src.api.routers.chat import chat_status
from src.core.settings import settings


def test_chat_status_reports_missing_watsonx_setting_names_only(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "watsonx")
    monkeypatch.setattr(settings, "watsonx_url", "https://cpd-<namespace>.apps.example")
    monkeypatch.setattr(settings, "watsonx_project_id", "your-project-id")
    monkeypatch.setattr(settings, "watsonx_username", "your-cpd-username")
    monkeypatch.setattr(settings, "watsonx_api_key", "your-cpd-api-key")
    monkeypatch.setattr(settings, "watsonx_token", "")

    status = chat_status()

    assert status["configured"] is False
    assert status["mode"] == "local_fallback"
    assert "WATSONX_URL" in status["missing_fields"]
    assert "WATSONX_PROJECT_ID" in status["missing_fields"]
    assert "WATSONX_API_KEY or WATSONX_TOKEN" in status["missing_fields"]
    assert "your-cpd-api-key" not in str(status)