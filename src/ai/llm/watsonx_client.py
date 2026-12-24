"""
watsonx_client.py
-----------------
Client for IBM Cloud Pak for Data (CPD) watsonx.ai text/chat endpoint.

Cloud Pak for Data 5.0 accepts a ZenApiKey authorization value made from the
base64-encoded ``username:api_key`` pair. No separate token-exchange request is
required. A prebuilt WATSONX_TOKEN may also include its authorization scheme.
"""

from __future__ import annotations

import logging
import base64
from typing import Any

import httpx

from src.core.settings import settings

log = logging.getLogger(__name__)

def _get_bearer_token() -> str:
    """Return a CPD ZenApiKey value or a user-supplied prebuilt token."""
    if settings.watsonx_token:
        return settings.watsonx_token.strip()

    if not settings.watsonx_username or not settings.watsonx_api_key:
        raise RuntimeError(
            "Set WATSONX_USERNAME + WATSONX_API_KEY (or WATSONX_TOKEN) in .env"
        )

    credentials = f"{settings.watsonx_username}:{settings.watsonx_api_key}".encode("utf-8")
    return base64.b64encode(credentials).decode("ascii")


def _authorization_header(token: str) -> str:
    if token.casefold().startswith(("zenapikey ", "bearer ")):
        return token
    return f"ZenApiKey {token}"


def _watsonx_base_url() -> str:
    base_url = settings.watsonx_url.rstrip("/")
    for suffix in ("/icp4d-api/v1/authorize", "/openapi/v1/authorize", "/openapi/v1"):
        if base_url.casefold().endswith(suffix):
            return base_url[:-len(suffix)]
    return base_url


def chat(
    messages: list[dict[str, str]],
    max_tokens: int = 2000,
    temperature: float = 0.0,
) -> str:
    """POST to CPD /ml/v1/text/chat and return the reply string."""
    return chat_with_usage(messages, max_tokens=max_tokens, temperature=temperature)[0]


def chat_with_usage(
    messages: list[dict[str, str]],
    max_tokens: int = 2000,
    temperature: float = 0.0,
) -> tuple[str, dict[str, Any]]:
    """Return the reply and provider-reported token usage when available."""
    token = _get_bearer_token()

    payload: dict[str, Any] = {
        "messages":          messages,
        "project_id":        settings.watsonx_project_id,
        "model_id":          settings.watsonx_model,
        "max_tokens":        max_tokens,
        "temperature":       temperature,
        "frequency_penalty": 0,
        "presence_penalty":  0,
        "top_p":             1,
        "stop":              [],
    }

    def _call(tok: str) -> httpx.Response:
        return httpx.post(
            f"{_watsonx_base_url()}/ml/v1/text/chat",
            params={"version": settings.watsonx_api_version},
            json=payload,
            headers={
                "Authorization": _authorization_header(tok),
                "Content-Type":  "application/json",
                "Accept":        "application/json",
            },
            verify=False,
            timeout=120,
        )

    resp = _call(token)

    if not resp.is_success:
        raise RuntimeError(f"CPD chat failed ({resp.status_code}): {resp.text[:400]}")

    data = resp.json()
    try:
        choice = data["choices"][0]
        message = choice["message"]

        # Reasoning models (e.g. gpt-oss-120b) put chain-of-thought in
        # 'reasoning_content' and the final answer in 'content'.
        content = message.get("content") or ""
        reasoning = message.get("reasoning_content") or ""

        if not content and reasoning:
            # Model ran out of tokens before writing 'content'.
            # Return what we can with a note.
            log.warning("Model produced only reasoning_content (finish_reason=%s) — max_tokens too low?",
                        choice.get('finish_reason'))
            # Extract the last paragraph of reasoning as a best-effort answer
            paragraphs = [p.strip() for p in reasoning.strip().split("\n\n") if p.strip()]
            excerpt = paragraphs[-1] if paragraphs else reasoning[-500:]
            content = (
                "⚠️ The model ran out of tokens while reasoning. "
                "Partial reasoning:\n\n" + excerpt
            )
            return content, _extract_usage(data)

        if choice.get("finish_reason") == "length" and content:
            log.warning("Response truncated (finish_reason=length) — returning partial content")

        return content, _extract_usage(data)
    except (KeyError, IndexError) as exc:
        raise RuntimeError(f"Unexpected CPD response: {data}") from exc


def _extract_usage(data: dict[str, Any]) -> dict[str, int | None]:
    usage = data.get("usage") or {}
    return {
        "input_tokens": _first_int(usage, "prompt_tokens", "input_tokens", "input_token_count"),
        "output_tokens": _first_int(usage, "completion_tokens", "output_tokens", "output_token_count"),
        "total_tokens": _first_int(usage, "total_tokens", "total_token_count"),
    }


def _first_int(values: dict[str, Any], *keys: str) -> int | None:
    for key in keys:
        value = values.get(key)
        if value is not None:
            try:
                return int(value)
            except (TypeError, ValueError):
                return None
    return None

