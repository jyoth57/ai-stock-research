from __future__ import annotations

import base64

from src.ai.llm import watsonx_client
from src.ai.llm.watsonx_client import _authorization_header, _get_bearer_token
from src.core.settings import settings


def test_cpd_api_key_uses_zenapikey_header(monkeypatch):
    monkeypatch.setattr(settings, "watsonx_token", "")
    monkeypatch.setattr(settings, "watsonx_username", "test-user")
    monkeypatch.setattr(settings, "watsonx_api_key", "test-key")

    token = _get_bearer_token()
    decoded = base64.b64decode(token).decode("utf-8")

    assert decoded == "test-user:test-key"
    assert _authorization_header(token) == f"ZenApiKey {token}"


def test_prebuilt_auth_scheme_is_preserved():
    assert _authorization_header("ZenApiKey prebuilt") == "ZenApiKey prebuilt"
    assert _authorization_header("Bearer prebuilt") == "Bearer prebuilt"


def test_chat_uses_cpd_endpoint_and_zenapikey_header(monkeypatch):
    monkeypatch.setattr(settings, "watsonx_url", "https://cpd.example.test/icp4d-api/v1/authorize")
    monkeypatch.setattr(settings, "watsonx_project_id", "project-test")
    monkeypatch.setattr(settings, "watsonx_model", "ibm/granite-test")
    monkeypatch.setattr(settings, "watsonx_api_version", "2023-05-29")
    monkeypatch.setattr(settings, "watsonx_username", "test-user")
    monkeypatch.setattr(settings, "watsonx_api_key", "test-key")
    monkeypatch.setattr(settings, "watsonx_token", "")
    captured = {}

    class Response:
        is_success = True
        status_code = 200
        text = ""

        def json(self):
            return {
                "choices": [{"message": {"content": "RSI measures momentum."}}],
                "usage": {"input_token_count": 11, "output_token_count": 7, "total_tokens": 18},
            }

    def fake_post(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return Response()

    monkeypatch.setattr(watsonx_client.httpx, "post", fake_post)
    answer, usage = watsonx_client.chat_with_usage([{"role": "user", "content": "Explain RSI"}])

    assert answer == "RSI measures momentum."
    assert captured["url"] == "https://cpd.example.test/ml/v1/text/chat"
    assert captured["headers"]["Authorization"].startswith("ZenApiKey ")
    assert usage == {"input_tokens": 11, "output_tokens": 7, "total_tokens": 18}