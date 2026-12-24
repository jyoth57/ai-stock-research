from __future__ import annotations

import hashlib
import hmac
import logging
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Literal
from uuid import uuid4

import httpx
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from src.api.dependencies.entitlements import get_current_entitlement, get_plan_catalog
from src.api.routers.auth import require_auth
from src.core.settings import settings
from src.database.audit_store import get_user_plan, revoke_one_time_plan, save_user_plan

router = APIRouter(tags=["billing"])
log = logging.getLogger(__name__)
_RAZORPAY_API = "https://api.razorpay.com/v1"


class CheckoutRequest(BaseModel):
    plan: Literal["edge", "intelligence"]
    billing_period: Literal["monthly", "annual", "one_time"]


class PaymentVerification(BaseModel):
    payment_id: str
    signature: str
    order_id: str | None = None
    subscription_id: str | None = None


def _gateway_request(method: str, path: str, payload: dict | None = None) -> dict:
    if not settings.razorpay_key_id or not settings.razorpay_key_secret:
        raise HTTPException(status_code=503, detail="Razorpay billing is not configured")
    try:
        response = httpx.request(
            method,
            f"{_RAZORPAY_API}{path}",
            auth=(settings.razorpay_key_id, settings.razorpay_key_secret),
            json=payload,
            timeout=20,
        )
        response.raise_for_status()
        return response.json()
    except httpx.HTTPError as exc:
        log.warning("Razorpay API request failed (%s %s)", method, path)
        raise HTTPException(status_code=502, detail="Payment provider request failed") from exc


@lru_cache(maxsize=16)
def _fetch_provider_plan(plan_id: str) -> dict:
    return _gateway_request("GET", f"/plans/{plan_id}")


def _user_for_request(request: Request) -> dict:
    user = require_auth(request)
    if not user:
        raise HTTPException(status_code=401, detail="Sign in before purchasing a plan")
    return user


def _billing_config(plan: str, period: str) -> tuple[str | None, int | None]:
    if period == "one_time":
        return None, getattr(settings, f"razorpay_{plan}_one_time_amount_paise")
    razorpay_period = "annual" if period == "annual" else "monthly"
    return getattr(settings, f"razorpay_{plan}_{razorpay_period}_plan_id"), None


def _plan_expiry(period: str, subscription: dict | None = None) -> datetime:
    if subscription:
        current_end = subscription.get("current_end")
        if current_end:
            return datetime.fromtimestamp(int(current_end), timezone.utc)
    days = 365 if period in {"annual", "one_time"} else 30
    return datetime.now(timezone.utc) + timedelta(days=days)


def _notes_match(notes: dict | None, email: str, plan: str, period: str) -> bool:
    notes = notes or {}
    return (
        str(notes.get("email", "")).strip().lower() == email.strip().lower()
        and notes.get("plan") == plan
        and notes.get("billing_period") == period
    )


def _checkout_signature(payload: PaymentVerification, secret: str) -> str:
    signed_value = (
        f"{payload.order_id}|{payload.payment_id}"
        if payload.order_id
        else f"{payload.payment_id}|{payload.subscription_id}"
    )
    return hmac.new(secret.encode(), signed_value.encode(), hashlib.sha256).hexdigest()


@router.get("/plans")
def plans():
    catalog = get_plan_catalog()
    for plan in catalog:
        prices: dict[str, dict] = {}
        if plan["id"] != "discover":
            for period in ("monthly", "annual"):
                plan_id, _ = _billing_config(plan["id"], period)
                if plan_id:
                    try:
                        item = _fetch_provider_plan(plan_id).get("item", {})
                        prices[period] = {"amount": item.get("amount"), "currency": item.get("currency")}
                    except HTTPException:
                        log.warning("Could not load Razorpay price for plan %s", plan["id"])
            amount = getattr(settings, f"razorpay_{plan['id']}_one_time_amount_paise")
            if amount:
                prices["one_time"] = {"amount": amount, "currency": settings.razorpay_currency}
        plan["prices"] = prices
    return {"plans": catalog, "currency": settings.razorpay_currency}


@router.get("/me")
def billing_me(request: Request):
    user = _user_for_request(request)
    return get_current_entitlement(request)


@router.post("/cancel")
def cancel_subscription(request: Request):
    user = _user_for_request(request)
    email = str(user["email"]).strip().lower()
    entitlement = get_user_plan(email)
    subscription_id = entitlement.get("provider_subscription_id")
    if entitlement.get("status") != "active" or not subscription_id:
        raise HTTPException(status_code=409, detail="No active Razorpay subscription to cancel")
    if entitlement.get("billing_period") not in {"monthly", "annual"}:
        raise HTTPException(status_code=409, detail="Only recurring subscriptions can be cancelled here")
    subscription = _gateway_request(
        "POST",
        f"/subscriptions/{subscription_id}/cancel",
        {"cancel_at_cycle_end": True},
    )
    expires_at = _plan_expiry(str(entitlement["billing_period"]), subscription)
    save_user_plan(
        email=email,
        plan=str(entitlement["plan"]),
        billing_period=str(entitlement["billing_period"]),
        status="active",
        expires_at=expires_at,
        provider_subscription_id=str(subscription_id),
        provider_payment_id=entitlement.get("provider_payment_id"),
    )
    return {"cancelled": True, "access_until": expires_at}


@router.post("/checkout")
def create_checkout(payload: CheckoutRequest, request: Request):
    user = _user_for_request(request)
    email = str(user["email"]).strip().lower()
    current_plan = get_user_plan(email)
    if current_plan.get("status") == "active" and current_plan.get("billing_period") in {"monthly", "annual"}:
        raise HTTPException(
            status_code=409,
            detail="An active subscription already exists. Cancel it and wait until the current period ends before changing plans.",
        )
    plan_id, amount = _billing_config(payload.plan, payload.billing_period)
    notes = {"email": email, "plan": payload.plan, "billing_period": payload.billing_period}

    if payload.billing_period == "one_time":
        if not amount:
            raise HTTPException(status_code=503, detail="One-time price is not configured for this plan")
        order = _gateway_request("POST", "/orders", {
            "amount": amount,
            "currency": settings.razorpay_currency,
            "receipt": uuid4().hex,
            "notes": notes,
        })
        return {
            "checkout_type": "order",
            "key_id": settings.razorpay_key_id,
            "order_id": order["id"],
            "amount": order["amount"],
            "currency": order["currency"],
            "plan": payload.plan,
            "billing_period": payload.billing_period,
        }

    if not plan_id:
        raise HTTPException(status_code=503, detail=f"{payload.billing_period.title()} price is not configured for this plan")
    subscription = _gateway_request("POST", "/subscriptions", {
        "plan_id": plan_id,
        "total_count": 100 if payload.billing_period == "annual" else 1200,
        "customer_notify": 1,
        "notes": notes,
    })
    return {
        "checkout_type": "subscription",
        "key_id": settings.razorpay_key_id,
        "subscription_id": subscription["id"],
        "plan": payload.plan,
        "billing_period": payload.billing_period,
    }


@router.post("/verify")
def verify_payment(payload: PaymentVerification, request: Request):
    user = _user_for_request(request)
    email = str(user["email"]).strip().lower()
    is_order = bool(payload.order_id)
    if is_order == bool(payload.subscription_id):
        raise HTTPException(status_code=400, detail="Provide exactly one order_id or subscription_id")

    secret = settings.razorpay_key_secret
    if not secret:
        raise HTTPException(status_code=503, detail="Razorpay billing is not configured")
    expected_signature = _checkout_signature(payload, secret)
    if not hmac.compare_digest(expected_signature, payload.signature):
        raise HTTPException(status_code=400, detail="Payment signature is invalid")

    if is_order:
        payment = _gateway_request("GET", f"/payments/{payload.payment_id}")
        if payment.get("status") != "captured":
            raise HTTPException(status_code=402, detail="Payment has not been captured")
        order = _gateway_request("GET", f"/orders/{payload.order_id}")
        if payment.get("order_id") != payload.order_id or order.get("status") != "paid":
            raise HTTPException(status_code=400, detail="Payment does not match a paid order")
        notes = order.get("notes") or {}
        period = "one_time"
        subscription = None
        provider_order_id = payload.order_id
        provider_subscription_id = None
    else:
        subscription = _gateway_request("GET", f"/subscriptions/{payload.subscription_id}")
        notes = subscription.get("notes") or {}
        period = str(notes.get("billing_period", ""))
        provider_order_id = None
        provider_subscription_id = payload.subscription_id

    plan = str(notes.get("plan", ""))
    if plan not in {"edge", "intelligence"} or period not in {"monthly", "annual", "one_time"}:
        raise HTTPException(status_code=400, detail="Payment metadata does not identify a valid plan")
    if not _notes_match(notes, email, plan, period):
        raise HTTPException(status_code=403, detail="Payment belongs to a different account")
    if is_order and period != "one_time":
        raise HTTPException(status_code=400, detail="Order is not a one-time plan purchase")
    if not is_order and period == "one_time":
        raise HTTPException(status_code=400, detail="Subscription has an invalid billing period")
    if not is_order and subscription.get("status") != "active":
        return {
            "plan": get_user_plan(email)["plan"],
            "pending_plan": plan,
            "billing_period": period,
            "status": "pending_activation",
        }

    expires_at = _plan_expiry(period, subscription)
    save_user_plan(
        email=email,
        plan=plan,
        billing_period=period,
        status="active",
        expires_at=expires_at,
        provider_order_id=provider_order_id,
        provider_subscription_id=provider_subscription_id,
        provider_payment_id=payload.payment_id,
    )
    return {"plan": plan, "billing_period": period, "status": "active", "expires_at": expires_at}


@router.post("/webhook")
async def razorpay_webhook(request: Request):
    if not settings.razorpay_webhook_secret:
        raise HTTPException(status_code=503, detail="Razorpay webhook is not configured")
    body = await request.body()
    signature = request.headers.get("X-Razorpay-Signature", "")
    expected_signature = hmac.new(
        settings.razorpay_webhook_secret.encode(), body, hashlib.sha256
    ).hexdigest()
    if not signature or not hmac.compare_digest(expected_signature, signature):
        raise HTTPException(status_code=400, detail="Webhook signature is invalid")
    try:
        event = await request.json()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Webhook body is invalid JSON") from exc

    event_name = event.get("event")
    if event_name == "order.paid":
        order = event.get("payload", {}).get("order", {}).get("entity", {})
        notes = order.get("notes") or {}
        email = str(notes.get("email", "")).strip().lower()
        plan = str(notes.get("plan", ""))
        if order.get("status") == "paid" and email and plan in {"edge", "intelligence"}:
            payment = event.get("payload", {}).get("payment", {}).get("entity", {})
            save_user_plan(
                email=email,
                plan=plan,
                billing_period="one_time",
                status="active",
                expires_at=datetime.now(timezone.utc) + timedelta(days=365),
                provider_order_id=order.get("id"),
                provider_payment_id=payment.get("id"),
            )
    if event_name == "payment.refunded":
        payment = event.get("payload", {}).get("payment", {}).get("entity", {})
        if payment.get("id"):
            revoke_one_time_plan(str(payment["id"]))
    if event_name and event_name.startswith("subscription."):
        subscription = event.get("payload", {}).get("subscription", {}).get("entity", {})
        notes = subscription.get("notes") or {}
        email = str(notes.get("email", "")).strip().lower()
        plan = str(notes.get("plan", ""))
        period = str(notes.get("billing_period", ""))
        if email and plan in {"edge", "intelligence"} and period in {"monthly", "annual"}:
            active = event_name in {
                "subscription.activated", "subscription.charged", "subscription.resumed",
            } and subscription.get("status") == "active"
            expires_at = _plan_expiry(period, subscription)
            if not active and subscription.get("status") in {"cancelled", "pending", "halted", "paused"} and subscription.get("current_end"):
                expires_at = datetime.fromtimestamp(int(subscription["current_end"]), timezone.utc)
                active = expires_at > datetime.now(timezone.utc)
            save_user_plan(
                email=email,
                plan=plan,
                billing_period=period,
                status="active" if active else str(subscription.get("status") or "inactive"),
                expires_at=expires_at,
                provider_subscription_id=subscription.get("id"),
            )
    return {"received": True}