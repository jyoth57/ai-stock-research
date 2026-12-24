from __future__ import annotations

import ipaddress
import logging
from datetime import datetime
from typing import Literal
from uuid import uuid4

from authlib.integrations.starlette_client import OAuth
from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field
from starlette.responses import RedirectResponse

from src.core.settings import settings
from src.database.audit_store import (
    check_database,
    end_session,
    get_admin_analytics,
    get_user_plan,
    prune_auth_analytics,
    record_analytics_event,
    record_login,
    touch_session,
    update_analytics_consent,
)

log = logging.getLogger(__name__)
router = APIRouter(tags=["auth"])


def _missing_oidc_settings() -> list[str]:
    missing = []
    if not settings.auth_oidc_discovery_url.strip():
        missing.append("AUTH_OIDC_DISCOVERY_URL")
    if not settings.auth_oidc_client_id.strip():
        missing.append("AUTH_OIDC_CLIENT_ID")
    if not settings.auth_oidc_client_secret.strip():
        missing.append("AUTH_OIDC_CLIENT_SECRET")
    if not settings.auth_admin_emails.strip():
        missing.append("AUTH_ADMIN_EMAILS")
    if settings.secret_key == "change-me-in-production":
        missing.append("SECRET_KEY")
    return missing


def _oidc_configured() -> bool:
    return not _missing_oidc_settings()


def require_auth(request: Request) -> dict | None:
    if not _oidc_configured():
        return None
    if not check_database():
        raise HTTPException(status_code=503, detail="PostgreSQL is unavailable")
    user = request.session.get("user")
    if not user:
        raise HTTPException(status_code=401, detail="Sign in required")
    return user


def _oidc_client():
    if not _oidc_configured():
        raise HTTPException(status_code=503, detail="IBM/Cloud Pak OIDC is not configured")
    oauth = OAuth()
    oauth.register(
        name="ibm_oidc",
        client_id=settings.auth_oidc_client_id,
        client_secret=settings.auth_oidc_client_secret,
        server_metadata_url=settings.auth_oidc_discovery_url,
        client_kwargs={"scope": "openid email profile"},
    )
    return oauth.ibm_oidc


@router.get("/status")
def auth_status():
    configured = _oidc_configured()
    database_ready = check_database() if configured else False
    return {
        "required": configured,
        "configured": configured,
        "database_ready": database_ready,
        "provider": "IBM/Cloud Pak OIDC",
        "missing_fields": _missing_oidc_settings(),
        "analytics_policy": "opt-in; masked IP; no external geolocation",
    }


@router.get("/me")
def auth_me(request: Request):
    user = request.session.get("user")
    if not user:
        raise HTTPException(status_code=401, detail="Not signed in")
    plan = get_user_plan(str(user["email"]))
    return {
        **user,
        "analytics_consent": bool(request.session.get("analytics_consent", False)),
        "plan": plan["plan"],
        "billing_period": plan["billing_period"],
        "plan_status": plan["status"],
        "plan_expires_at": plan["expires_at"],
    }


@router.get("/login", name="auth_login")
async def auth_login(request: Request, analytics_consent: bool = Query(False)):
    if not _oidc_configured():
        raise HTTPException(status_code=503, detail={"missing_fields": _missing_oidc_settings()})
    if not check_database():
        raise HTTPException(status_code=503, detail="PostgreSQL is unavailable")
    request.session["analytics_consent"] = analytics_consent
    redirect_uri = settings.auth_oidc_redirect_uri or str(request.url_for("auth_callback"))
    return await _oidc_client().authorize_redirect(request, redirect_uri)


@router.get("/callback", name="auth_callback")
async def auth_callback(request: Request):
    client = _oidc_client()
    token = await client.authorize_access_token(request)
    claims = token.get("userinfo") or await client.userinfo(token=token)
    email = str(claims.get("email", "")).strip().lower()
    if not email:
        raise HTTPException(status_code=403, detail="Identity provider did not return an email address")

    admin_emails = {value.strip().lower() for value in settings.auth_admin_emails.split(",") if value.strip()}
    role = "admin" if email in admin_emails else "user"
    consent = bool(request.session.get("analytics_consent", False))
    session_id = str(uuid4())
    remote_ip = request.client.host if request.client else ""
    ip_prefix = _masked_ip(remote_ip) if consent else None
    user_agent = request.headers.get("user-agent", "")[:500] if consent else None
    display_name = str(claims.get("name") or claims.get("preferred_username") or email)

    record_login(
        email=email,
        oidc_subject=str(claims.get("sub", email)),
        display_name=display_name,
        role=role,
        session_id=session_id,
        ip_prefix=ip_prefix,
        user_agent=user_agent,
        analytics_consent=consent,
    )
    prune_auth_analytics()
    request.session.clear()
    request.session["user"] = {"email": email, "display_name": display_name, "role": role}
    request.session["session_id"] = session_id
    request.session["analytics_consent"] = consent
    return RedirectResponse(settings.auth_frontend_url, status_code=303)


@router.post("/logout")
def auth_logout(request: Request):
    session_id = request.session.get("session_id")
    if session_id:
        end_session(str(session_id))
    request.session.clear()
    return {"status": "signed_out"}


class AnalyticsConsent(BaseModel):
    enabled: bool


@router.post("/consent")
def analytics_consent(payload: AnalyticsConsent, request: Request):
    user = request.session.get("user")
    session_id = request.session.get("session_id")
    if not user or not session_id:
        raise HTTPException(status_code=401, detail="Sign in required")
    remote_ip = request.client.host if request.client else ""
    updated = update_analytics_consent(
        session_id=str(session_id),
        email=str(user["email"]),
        enabled=payload.enabled,
        ip_prefix=_masked_ip(remote_ip) if payload.enabled else None,
        user_agent=request.headers.get("user-agent", "") if payload.enabled else None,
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Session not found")
    request.session["analytics_consent"] = payload.enabled
    return {"analytics_consent": payload.enabled}


@router.post("/heartbeat")
def auth_heartbeat(request: Request):
    user = request.session.get("user")
    session_id = request.session.get("session_id")
    if not user or not session_id:
        raise HTTPException(status_code=401, detail="Sign in required")
    updated = touch_session(session_id=str(session_id), email=str(user["email"]))
    if not updated:
        raise HTTPException(status_code=404, detail="Session not found")
    return {"ok": True}


class AnalyticsEvent(BaseModel):
    event_type: Literal["view", "action"] = "view"
    view: str = Field(min_length=1, max_length=80)
    dashboard: str | None = Field(None, max_length=80)
    symbol: str | None = Field(None, max_length=40)


@router.post("/events")
def analytics_event(event: AnalyticsEvent, request: Request):
    user = request.session.get("user")
    session_id = request.session.get("session_id")
    if not user or not session_id:
        raise HTTPException(status_code=401, detail="Sign in required")
    if not request.session.get("analytics_consent", False):
        return {"recorded": False, "reason": "analytics_consent_not_granted"}
    record_analytics_event(
        session_id=str(session_id),
        email=str(user["email"]),
        event_type=event.event_type,
        view=event.view,
        dashboard=event.dashboard,
        symbol=event.symbol,
    )
    return {"recorded": True}


@router.get("/analytics")
def user_analytics(request: Request, days: int = Query(30, ge=1, le=365)):
    user = request.session.get("user")
    if not user:
        raise HTTPException(status_code=401, detail="Sign in required")
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Admin access required")
    return get_admin_analytics(days=days)


def _masked_ip(value: str) -> str | None:
    try:
        address = ipaddress.ip_address(value)
        prefix = 24 if address.version == 4 else 48
        return str(ipaddress.ip_network(f"{address}/{prefix}", strict=False))
    except ValueError:
        return None