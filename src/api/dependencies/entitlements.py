from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable

from fastapi import HTTPException, Request

from src.api.routers.auth import require_auth
from src.core.settings import settings
from src.database.audit_store import get_user_plan

PLAN_RANK = {"discover": 0, "edge": 1, "intelligence": 2}

_FEATURES = [
    {"id": "market_overview", "label": "Market overview", "available": True},
    {"id": "stock_profiles", "label": "Basic stock profiles", "available": True},
    {"id": "basic_indicators", "label": "Simple technical indicators", "available": True},
    {"id": "discover_watchlists", "label": "1 watchlist · 10 stocks", "available": False},
    {"id": "advanced_screeners", "label": "Advanced screeners", "available": True},
    {"id": "relative_strength_stage2", "label": "Relative strength & Stage 2", "available": True},
    {"id": "portfolio_analytics", "label": "Portfolio analytics", "available": False},
    {"id": "ai_recommendations", "label": "Personalized AI recommendations", "available": False},
    {"id": "ai_copilot", "label": "AI research copilot", "available": True},
    {"id": "ai_entry_exit", "label": "AI entry/exit analysis", "available": True},
    {"id": "portfolio_risk", "label": "Portfolio risk intelligence", "available": False},
    {"id": "signal_alerts", "label": "Signal alerts & explanations", "available": False},
    {"id": "edge_watchlists", "label": "5 watchlists · 100 stocks", "available": False},
    {"id": "intelligence_watchlists", "label": "20 watchlists · 500 stocks", "available": False},
]

_PLAN_FEATURES = {
    "discover": {
        "market_overview", "stock_profiles", "basic_indicators", "discover_watchlists",
    },
    "edge": {
        "market_overview", "stock_profiles", "basic_indicators", "discover_watchlists",
        "advanced_screeners", "relative_strength_stage2", "portfolio_analytics",
        "edge_watchlists",
    },
    "intelligence": {
        "market_overview", "stock_profiles", "basic_indicators", "discover_watchlists",
        "advanced_screeners", "relative_strength_stage2", "portfolio_analytics",
        "ai_recommendations", "ai_copilot", "ai_entry_exit", "portfolio_risk",
        "signal_alerts", "edge_watchlists", "intelligence_watchlists",
    },
}


def get_current_entitlement(request: Request) -> dict[str, Any]:
    user = require_auth(request)
    if user is None:
        return {
            "plan": "discover",
            "billing_period": "free",
            "status": "active",
            "expires_at": None,
            "guest_mode": True,
        }
    return get_user_plan(str(user["email"]))


def require_plan(minimum_plan: str) -> Callable[[Request], dict[str, Any]]:
    if minimum_plan not in PLAN_RANK:
        raise ValueError(f"Unknown plan: {minimum_plan}")

    def check_plan(request: Request) -> dict[str, Any]:
        entitlement = get_current_entitlement(request)
        if entitlement.get("guest_mode"):
            return entitlement
        current_plan = str(entitlement.get("plan", "discover"))
        expiry = entitlement.get("expires_at")
        if expiry is not None:
            if expiry.tzinfo is None:
                expiry = expiry.replace(tzinfo=timezone.utc)
            if expiry <= datetime.now(timezone.utc):
                current_plan = "discover"
        if entitlement.get("status") != "active":
            current_plan = "discover"
        if PLAN_RANK.get(current_plan, 0) < PLAN_RANK[minimum_plan]:
            raise HTTPException(
                status_code=403,
                detail={
                    "code": "plan_required",
                    "required_plan": minimum_plan,
                    "current_plan": current_plan,
                },
            )
        return entitlement

    return check_plan


def _checkout_options(plan_code: str) -> dict[str, bool]:
    if plan_code == "discover":
        return {"monthly": False, "annual": False, "one_time": False}
    prefix = f"razorpay_{plan_code}_"
    return {
        "monthly": bool(getattr(settings, f"{prefix}monthly_plan_id")),
        "annual": bool(getattr(settings, f"{prefix}annual_plan_id")),
        "one_time": bool(getattr(settings, f"{prefix}one_time_amount_paise")),
    }


def get_plan_catalog() -> list[dict[str, Any]]:
    plans = []
    for code, name, subtitle in (
        ("discover", "Discover", "Explore markets"),
        ("edge", "Edge", "Research with an edge"),
        ("intelligence", "Intelligence", "AI research suite"),
    ):
        features = [
            {**feature, "included": feature["id"] in _PLAN_FEATURES[code]}
            for feature in _FEATURES
        ]
        plans.append({
            "id": code,
            "name": name,
            "subtitle": subtitle,
            "features": features,
            "checkout_options": _checkout_options(code),
        })
    return plans