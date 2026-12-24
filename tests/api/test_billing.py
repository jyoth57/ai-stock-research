from __future__ import annotations

import hashlib
import hmac
import json
from uuid import uuid4

from fastapi.testclient import TestClient

from src.api.main import app
from src.api.routers import billing
from src.core.settings import settings
from src.database.audit_store import _engine_for, get_user_plan, record_login


def _configure_billing_db(monkeypatch, tmp_path):
    database_url = f"sqlite:///{(tmp_path / 'billing-test.sqlite3').as_posix()}"
    monkeypatch.setattr(settings, "database_url", database_url)
    _engine_for.cache_clear()
    email = "buyer@example.com"
    record_login(
        email=email,
        oidc_subject="buyer-subject",
        display_name="Buyer",
        role="user",
        session_id=str(uuid4()),
        ip_prefix=None,
        user_agent=None,
        analytics_consent=False,
    )
    return email


def _signed_webhook(event: dict, secret: str) -> tuple[bytes, str]:
    body = json.dumps(event, separators=(",", ":")).encode()
    signature = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return body, signature


def test_order_paid_webhook_activates_one_time_plan_and_refund_revokes_it(monkeypatch, tmp_path):
    email = _configure_billing_db(monkeypatch, tmp_path)
    secret = "test-webhook-secret"
    monkeypatch.setattr(settings, "razorpay_webhook_secret", secret)
    client = TestClient(app)
    paid_event = {
        "event": "order.paid",
        "payload": {
            "order": {"entity": {
                "id": "order_test",
                "status": "paid",
                "notes": {"email": email, "plan": "edge", "billing_period": "one_time"},
            }},
            "payment": {"entity": {"id": "pay_test"}},
        },
    }
    body, signature = _signed_webhook(paid_event, secret)

    response = client.post("/api/billing/webhook", content=body, headers={"X-Razorpay-Signature": signature})

    assert response.status_code == 200
    assert get_user_plan(email)["plan"] == "edge"

    refund_event = {"event": "payment.refunded", "payload": {"payment": {"entity": {"id": "pay_test"}}}}
    body, signature = _signed_webhook(refund_event, secret)
    response = client.post("/api/billing/webhook", content=body, headers={"X-Razorpay-Signature": signature})

    assert response.status_code == 200
    refunded_plan = get_user_plan(email)
    assert refunded_plan["plan"] == "discover"
    assert refunded_plan["status"] == "refunded"


def test_subscription_only_grants_plan_after_razorpay_activation(monkeypatch, tmp_path):
    email = _configure_billing_db(monkeypatch, tmp_path)
    secret = "test-webhook-secret"
    monkeypatch.setattr(settings, "razorpay_webhook_secret", secret)
    client = TestClient(app)

    def send_subscription_event(event_name: str, status: str):
        event = {
            "event": event_name,
            "payload": {"subscription": {"entity": {
                "id": "sub_test",
                "status": status,
                "current_end": 2_000_000_000,
                "notes": {"email": email, "plan": "intelligence", "billing_period": "monthly"},
            }}},
        }
        body, signature = _signed_webhook(event, secret)
        return client.post("/api/billing/webhook", content=body, headers={"X-Razorpay-Signature": signature})

    assert send_subscription_event("subscription.authenticated", "authenticated").status_code == 200
    assert get_user_plan(email)["plan"] == "discover"

    assert send_subscription_event("subscription.activated", "active").status_code == 200
    assert get_user_plan(email)["plan"] == "intelligence"


def test_invalid_webhook_signature_is_rejected(monkeypatch):
    monkeypatch.setattr(settings, "razorpay_webhook_secret", "configured-secret")
    client = TestClient(app)

    response = client.post(
        "/api/billing/webhook",
        content=b'{"event":"order.paid"}',
        headers={"X-Razorpay-Signature": "invalid"},
    )

    assert response.status_code == 400


def test_active_subscription_cannot_start_a_second_checkout(monkeypatch):
    monkeypatch.setattr(billing, "require_auth", lambda request: {"email": "buyer@example.com"})
    monkeypatch.setattr(billing, "get_user_plan", lambda email: {
        "plan": "edge",
        "billing_period": "monthly",
        "status": "active",
        "provider_subscription_id": "sub_active",
    })
    client = TestClient(app)

    response = client.post("/api/billing/checkout", json={"plan": "intelligence", "billing_period": "monthly"})

    assert response.status_code == 409