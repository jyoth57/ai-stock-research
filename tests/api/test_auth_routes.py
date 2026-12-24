from __future__ import annotations

from fastapi.testclient import TestClient

from src.api.main import app
from src.api.routers.auth import _masked_ip


def test_unconfigured_oidc_keeps_local_app_in_guest_mode(monkeypatch):
    from src.api.services import stock_filter

    monkeypatch.setattr(stock_filter, "current_stock_symbols", lambda: {"RELIANCE"})
    client = TestClient(app)

    status = client.get("/api/auth/status")
    health = client.get("/api/health")
    scan = client.get("/api/screener/scan")

    assert status.status_code == 200
    assert status.json()["required"] is False
    assert status.json()["provider"] == "IBM/Cloud Pak OIDC"
    assert health.status_code == 200
    assert scan.status_code == 200


def test_analytics_and_admin_routes_require_auth():
    client = TestClient(app)

    assert client.post("/api/auth/events", json={"view": "home"}).status_code == 401
    assert client.get("/api/auth/analytics").status_code == 401


def test_plan_catalog_lists_all_tiers_and_feature_availability():
    client = TestClient(app)

    response = client.get("/api/billing/plans")

    assert response.status_code == 200
    plans = {plan["id"]: plan for plan in response.json()["plans"]}
    assert set(plans) == {"discover", "edge", "intelligence"}
    edge_features = {feature["id"]: feature for feature in plans["edge"]["features"]}
    assert edge_features["advanced_screeners"]["included"] is True
    assert edge_features["advanced_screeners"]["available"] is True
    assert edge_features["portfolio_analytics"]["included"] is True
    assert edge_features["portfolio_analytics"]["available"] is False


def test_paid_features_require_their_plan_for_authenticated_discover_users(monkeypatch):
    from src.api.dependencies import entitlements

    monkeypatch.setattr(entitlements, "require_auth", lambda request: {"email": "free@example.com"})
    monkeypatch.setattr(entitlements, "get_user_plan", lambda email: {
        "plan": "discover", "billing_period": "free", "status": "active", "expires_at": None,
    })
    client = TestClient(app)

    extended_scan = client.get("/api/screener/scan/extended")
    prediction = client.get("/api/stocks/RELIANCE/prediction")
    chat = client.post("/api/chat", json={"question": "Analyze RELIANCE", "history": []})

    assert extended_scan.status_code == 403
    assert extended_scan.json()["detail"]["required_plan"] == "edge"
    assert prediction.status_code == 403
    assert prediction.json()["detail"]["required_plan"] == "intelligence"
    assert chat.status_code == 403
    assert chat.json()["detail"]["required_plan"] == "intelligence"


def test_ip_masking_keeps_only_network_prefix():
    assert _masked_ip("203.0.113.42") == "203.0.113.0/24"
    assert _masked_ip("2001:db8:abcd:12::1234") == "2001:db8:abcd::/48"
    assert _masked_ip("not-an-ip") is None