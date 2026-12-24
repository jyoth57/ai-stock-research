from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any
from uuid import uuid4

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    case,
    create_engine,
    func,
    select,
)
from sqlalchemy.engine import Engine

from src.core.settings import settings

_LOCK = threading.RLock()
_METADATA = MetaData()

llm_usage = Table(
    "llm_usage", _METADATA,
    Column("id", String(36), primary_key=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("provider", String(40), nullable=False),
    Column("model", String(200), nullable=False),
    Column("input_tokens", Integer, nullable=False),
    Column("output_tokens", Integer, nullable=False),
    Column("total_tokens", Integer, nullable=False),
    Column("input_cost_usd", Float),
    Column("output_cost_usd", Float),
    Column("total_cost_usd", Float),
    Column("usage_source", String(30), nullable=False),
    Column("status", String(30), nullable=False),
    Column("duration_ms", Integer, nullable=False),
)

auth_users = Table(
    "auth_users", _METADATA,
    Column("email", String(320), primary_key=True),
    Column("oidc_subject", String(500), unique=True),
    Column("display_name", String(200), nullable=False),
    Column("role", String(20), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("last_login_at", DateTime(timezone=True), nullable=False),
)

user_plans = Table(
    "user_plans", _METADATA,
    Column("email", String(320), ForeignKey("auth_users.email"), primary_key=True),
    Column("plan", String(30), nullable=False, default="discover"),
    Column("billing_period", String(20), nullable=False, default="free"),
    Column("status", String(30), nullable=False, default="active"),
    Column("expires_at", DateTime(timezone=True)),
    Column("provider_order_id", String(100), unique=True),
    Column("provider_subscription_id", String(100), unique=True),
    Column("provider_payment_id", String(100), unique=True),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)

auth_sessions = Table(
    "auth_sessions", _METADATA,
    Column("session_id", String(36), primary_key=True),
    Column("email", String(320), ForeignKey("auth_users.email"), nullable=False),
    Column("started_at", DateTime(timezone=True), nullable=False),
    Column("last_seen_at", DateTime(timezone=True), nullable=False),
    Column("ended_at", DateTime(timezone=True)),
    Column("ip_prefix", String(64)),
    Column("user_agent", Text),
    Column("analytics_consent", Boolean, nullable=False),
)

analytics_events = Table(
    "analytics_events", _METADATA,
    Column("event_id", String(36), primary_key=True),
    Column("session_id", String(36), ForeignKey("auth_sessions.session_id"), nullable=False),
    Column("email", String(320), ForeignKey("auth_users.email"), nullable=False),
    Column("occurred_at", DateTime(timezone=True), nullable=False),
    Column("event_type", String(40), nullable=False),
    Column("view", String(80), nullable=False),
    Column("dashboard", String(80)),
    Column("symbol", String(40)),
)

auth_events = Table(
    "auth_events", _METADATA,
    Column("event_id", String(36), primary_key=True),
    Column("session_id", String(36)),
    Column("email", String(320), nullable=False),
    Column("occurred_at", DateTime(timezone=True), nullable=False),
    Column("event_type", String(30), nullable=False),
    Column("ip_prefix", String(64)),
)


@lru_cache(maxsize=8)
def _engine_for(url: str) -> Engine:
    connect_args = (
        {"check_same_thread": False}
        if url.startswith("sqlite:")
        else {"connect_timeout": 2}
        if url.startswith("postgresql:")
        else {}
    )
    engine = create_engine(url, pool_pre_ping=True, connect_args=connect_args)
    _METADATA.create_all(engine)
    return engine


def get_engine(path: Path | None = None) -> Engine:
    if path is not None:
        sqlite_path = path.resolve().as_posix()
        return _engine_for(f"sqlite:///{sqlite_path}")
    return _engine_for(settings.database_url)


def record_usage(
    usage: dict[str, Any],
    *,
    status: str,
    duration_ms: int,
    path: Path | None = None,
) -> None:
    now = datetime.now(timezone.utc)
    record = {
        "id": str(uuid4()),
        "created_at": now,
        "provider": str(usage.get("provider", "unknown")),
        "model": str(usage.get("model", "unknown")),
        "input_tokens": int(usage.get("input_tokens", 0) or 0),
        "output_tokens": int(usage.get("output_tokens", 0) or 0),
        "total_tokens": int(usage.get("total_tokens", 0) or 0),
        "input_cost_usd": usage.get("input_cost_usd"),
        "output_cost_usd": usage.get("output_cost_usd"),
        "total_cost_usd": usage.get("total_cost_usd"),
        "usage_source": str(usage.get("usage_source", "unknown")),
        "status": status,
        "duration_ms": max(0, int(duration_ms)),
    }
    with _LOCK, get_engine(path).begin() as connection:
        connection.execute(llm_usage.insert().values(**record))


def get_usage(days: int = 30, limit: int = 100, path: Path | None = None) -> dict[str, Any]:
    since = datetime.now(timezone.utc) - timedelta(days=days)
    summary_query = select(
        func.count(llm_usage.c.id).label("requests"),
        func.coalesce(func.sum(llm_usage.c.input_tokens), 0).label("input_tokens"),
        func.coalesce(func.sum(llm_usage.c.output_tokens), 0).label("output_tokens"),
        func.coalesce(func.sum(llm_usage.c.total_tokens), 0).label("total_tokens"),
        func.sum(llm_usage.c.total_cost_usd).label("total_cost_usd"),
        func.sum(case((llm_usage.c.total_cost_usd.is_not(None), 1), else_=0)).label("priced_requests"),
        func.coalesce(func.avg(llm_usage.c.duration_ms), 0).label("average_duration_ms"),
    ).where(llm_usage.c.created_at >= since)
    model_query = select(
        llm_usage.c.provider,
        llm_usage.c.model,
        func.count(llm_usage.c.id).label("requests"),
        func.sum(llm_usage.c.input_tokens).label("input_tokens"),
        func.sum(llm_usage.c.output_tokens).label("output_tokens"),
        func.sum(llm_usage.c.total_tokens).label("total_tokens"),
        func.sum(llm_usage.c.total_cost_usd).label("total_cost_usd"),
    ).where(llm_usage.c.created_at >= since).group_by(llm_usage.c.provider, llm_usage.c.model).order_by(func.count(llm_usage.c.id).desc())
    records_query = select(
        llm_usage.c.created_at,
        llm_usage.c.provider,
        llm_usage.c.model,
        llm_usage.c.input_tokens,
        llm_usage.c.output_tokens,
        llm_usage.c.total_tokens,
        llm_usage.c.input_cost_usd,
        llm_usage.c.output_cost_usd,
        llm_usage.c.total_cost_usd,
        llm_usage.c.usage_source,
        llm_usage.c.status,
        llm_usage.c.duration_ms,
    ).where(llm_usage.c.created_at >= since).order_by(llm_usage.c.created_at.desc()).limit(limit)

    with _LOCK, get_engine(path).connect() as connection:
        summary = dict(connection.execute(summary_query).mappings().one())
        models = [dict(row) for row in connection.execute(model_query).mappings()]
        records = [dict(row) for row in connection.execute(records_query).mappings()]

    return {
        "period_days": days,
        "summary": summary,
        "models": models,
        "records": records,
        "storage_backend": "sqlite_test" if path is not None else "postgresql",
    }


def check_database(path: Path | None = None) -> bool:
    try:
        with get_engine(path).connect() as connection:
            connection.execute(select(1))
        return True
    except Exception:
        return False


def record_login(
    *,
    email: str,
    oidc_subject: str,
    display_name: str,
    role: str,
    session_id: str,
    ip_prefix: str | None,
    user_agent: str | None,
    analytics_consent: bool,
    path: Path | None = None,
) -> None:
    now = datetime.now(timezone.utc)
    normalized_email = email.strip().lower()
    with _LOCK, get_engine(path).begin() as connection:
        user = connection.execute(select(auth_users.c.email).where(auth_users.c.email == normalized_email)).first()
        if user:
            connection.execute(auth_users.update().where(auth_users.c.email == normalized_email).values(
                oidc_subject=oidc_subject, display_name=display_name, role=role, last_login_at=now,
            ))
        else:
            connection.execute(auth_users.insert().values(
                email=normalized_email, oidc_subject=oidc_subject, display_name=display_name,
                role=role, created_at=now, last_login_at=now,
            ))
        connection.execute(auth_sessions.insert().values(
            session_id=session_id, email=normalized_email, started_at=now, last_seen_at=now,
            ended_at=None, ip_prefix=ip_prefix if analytics_consent else None,
            user_agent=user_agent if analytics_consent else None, analytics_consent=analytics_consent,
        ))
        connection.execute(auth_events.insert().values(
            event_id=str(uuid4()), session_id=session_id, email=normalized_email,
            occurred_at=now, event_type="login",
            ip_prefix=ip_prefix if analytics_consent else None,
        ))


def get_user_plan(email: str, path: Path | None = None) -> dict[str, Any]:
    normalized_email = email.strip().lower()
    with _LOCK, get_engine(path).connect() as connection:
        row = connection.execute(
            select(user_plans).where(user_plans.c.email == normalized_email)
        ).mappings().first()
    if not row:
        return {"plan": "discover", "billing_period": "free", "status": "active", "expires_at": None}
    plan = dict(row)
    expires_at = plan["expires_at"]
    if plan["status"] == "active" and expires_at is not None:
        expiry = expires_at.replace(tzinfo=timezone.utc) if expires_at.tzinfo is None else expires_at
        if expiry <= datetime.now(timezone.utc):
            plan["status"] = "expired"
            plan["plan"] = "discover"
    elif plan["status"] != "active":
        plan["plan"] = "discover"
    return plan


def save_user_plan(
    *,
    email: str,
    plan: str,
    billing_period: str,
    status: str,
    expires_at: datetime | None,
    provider_order_id: str | None = None,
    provider_subscription_id: str | None = None,
    provider_payment_id: str | None = None,
    path: Path | None = None,
) -> None:
    normalized_email = email.strip().lower()
    values = {
        "email": normalized_email,
        "plan": plan,
        "billing_period": billing_period,
        "status": status,
        "expires_at": expires_at,
        "provider_order_id": provider_order_id,
        "provider_subscription_id": provider_subscription_id,
        "provider_payment_id": provider_payment_id,
        "updated_at": datetime.now(timezone.utc),
    }
    with _LOCK, get_engine(path).begin() as connection:
        existing = connection.execute(
            select(user_plans.c.email).where(user_plans.c.email == normalized_email)
        ).first()
        if existing:
            connection.execute(
                user_plans.update().where(user_plans.c.email == normalized_email).values(**values)
            )
        else:
            connection.execute(user_plans.insert().values(**values))


def revoke_one_time_plan(payment_id: str, path: Path | None = None) -> bool:
    now = datetime.now(timezone.utc)
    with _LOCK, get_engine(path).begin() as connection:
        result = connection.execute(
            user_plans.update()
            .where(
                user_plans.c.provider_payment_id == payment_id,
                user_plans.c.billing_period == "one_time",
            )
            .values(plan="discover", status="refunded", expires_at=now, updated_at=now)
        )
        return result.rowcount > 0


def end_session(session_id: str, path: Path | None = None) -> None:
    now = datetime.now(timezone.utc)
    with _LOCK, get_engine(path).begin() as connection:
        session = connection.execute(select(auth_sessions).where(auth_sessions.c.session_id == session_id)).mappings().first()
        if not session or session["ended_at"] is not None:
            return
        connection.execute(auth_sessions.update().where(auth_sessions.c.session_id == session_id).values(
            ended_at=now, last_seen_at=now,
        ))
        connection.execute(auth_events.insert().values(
            event_id=str(uuid4()), session_id=session_id, email=session["email"],
            occurred_at=now, event_type="logout",
            ip_prefix=session["ip_prefix"] if session["analytics_consent"] else None,
        ))


def record_analytics_event(
    *,
    session_id: str,
    email: str,
    event_type: str,
    view: str,
    dashboard: str | None = None,
    symbol: str | None = None,
    path: Path | None = None,
) -> None:
    now = datetime.now(timezone.utc)
    with _LOCK, get_engine(path).begin() as connection:
        session = connection.execute(select(auth_sessions.c.analytics_consent).where(
            auth_sessions.c.session_id == session_id,
            auth_sessions.c.email == email.strip().lower(),
            auth_sessions.c.ended_at.is_(None),
        )).scalar_one_or_none()
        if not session:
            return
        connection.execute(analytics_events.insert().values(
            event_id=str(uuid4()), session_id=session_id, email=email.strip().lower(),
            occurred_at=now, event_type=event_type[:40], view=view[:80],
            dashboard=dashboard[:80] if dashboard else None,
            symbol=symbol[:40] if symbol else None,
        ))
        connection.execute(auth_sessions.update().where(auth_sessions.c.session_id == session_id).values(last_seen_at=now))


def touch_session(*, session_id: str, email: str, path: Path | None = None) -> bool:
    now = datetime.now(timezone.utc)
    with _LOCK, get_engine(path).begin() as connection:
        result = connection.execute(auth_sessions.update().where(
            auth_sessions.c.session_id == session_id,
            auth_sessions.c.email == email.strip().lower(),
            auth_sessions.c.ended_at.is_(None),
        ).values(last_seen_at=now))
        return result.rowcount > 0


def update_analytics_consent(
    *,
    session_id: str,
    email: str,
    enabled: bool,
    ip_prefix: str | None = None,
    user_agent: str | None = None,
    path: Path | None = None,
) -> bool:
    with _LOCK, get_engine(path).begin() as connection:
        result = connection.execute(auth_sessions.update().where(
            auth_sessions.c.session_id == session_id,
            auth_sessions.c.email == email.strip().lower(),
            auth_sessions.c.ended_at.is_(None),
        ).values(
            analytics_consent=enabled,
            ip_prefix=ip_prefix if enabled else None,
            user_agent=user_agent[:500] if enabled and user_agent else None,
            last_seen_at=datetime.now(timezone.utc),
        ))
        if result.rowcount == 0:
            return False
        if not enabled:
            connection.execute(analytics_events.delete().where(analytics_events.c.session_id == session_id))
            connection.execute(auth_events.update().where(auth_events.c.session_id == session_id).values(ip_prefix=None))
        return True


def prune_auth_analytics(retention_days: int | None = None, path: Path | None = None) -> None:
    keep_days = retention_days or settings.analytics_retention_days
    cutoff = datetime.now(timezone.utc) - timedelta(days=keep_days)
    with _LOCK, get_engine(path).begin() as connection:
        connection.execute(analytics_events.delete().where(analytics_events.c.occurred_at < cutoff))
        connection.execute(auth_events.delete().where(auth_events.c.occurred_at < cutoff))
        connection.execute(auth_sessions.delete().where(
            auth_sessions.c.ended_at.is_not(None),
            auth_sessions.c.ended_at < cutoff,
        ))


def get_admin_analytics(days: int = 30, path: Path | None = None) -> dict[str, Any]:
    since = datetime.now(timezone.utc) - timedelta(days=days)
    with _LOCK, get_engine(path).connect() as connection:
        sessions = [dict(row) for row in connection.execute(select(
            auth_sessions.c.session_id, auth_sessions.c.email, auth_sessions.c.started_at,
            auth_sessions.c.last_seen_at, auth_sessions.c.ended_at, auth_sessions.c.ip_prefix,
            auth_sessions.c.analytics_consent,
        ).where(auth_sessions.c.started_at >= since).order_by(auth_sessions.c.started_at.desc())).mappings()]
        users = [dict(row) for row in connection.execute(select(
            auth_users.c.email, auth_users.c.display_name, auth_users.c.role,
            auth_users.c.created_at, auth_users.c.last_login_at,
        ).order_by(auth_users.c.last_login_at.desc())).mappings()]
        top_views = [dict(row) for row in connection.execute(select(
            analytics_events.c.view, analytics_events.c.dashboard, func.count().label("events"),
        ).where(analytics_events.c.occurred_at >= since).group_by(
            analytics_events.c.view, analytics_events.c.dashboard,
        ).order_by(func.count().desc()).limit(20)).mappings()]

    durations = []
    for session in sessions:
        end = session["ended_at"] or session["last_seen_at"]
        durations.append(max(0, int((end - session["started_at"]).total_seconds())))
    return {
        "period_days": days,
        "users": users,
        "sessions": sessions,
        "top_views": top_views,
        "summary": {
            "users": len({session["email"] for session in sessions}),
            "sessions": len(sessions),
            "average_session_seconds": round(sum(durations) / len(durations), 1) if durations else 0,
            "consented_sessions": sum(bool(session["analytics_consent"]) for session in sessions),
        },
    }