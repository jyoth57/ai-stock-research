from __future__ import annotations

from src.api.routers.chat import _llm_available
from src.core.settings import settings


def test_placeholder_watsonx_settings_do_not_enable_external_chat(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "watsonx")
    monkeypatch.setattr(settings, "watsonx_url", "https://cpd-<namespace>.apps.example")
    monkeypatch.setattr(settings, "watsonx_project_id", "your-project-id")
    monkeypatch.setattr(settings, "watsonx_token", "")
    monkeypatch.setattr(settings, "watsonx_username", "your-cpd-username")
    monkeypatch.setattr(settings, "watsonx_api_key", "your-cpd-api-key")

    assert not _llm_available()


def test_complete_watsonx_settings_enable_external_chat(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "watsonx")
    monkeypatch.setattr(settings, "watsonx_url", "https://cpd.example.com")
    monkeypatch.setattr(settings, "watsonx_project_id", "project-123")
    monkeypatch.setattr(settings, "watsonx_token", "bearer-token-value")
    monkeypatch.setattr(settings, "watsonx_username", "")
    monkeypatch.setattr(settings, "watsonx_api_key", "")

    assert _llm_available()