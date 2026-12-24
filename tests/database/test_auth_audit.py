from __future__ import annotations

from src.database.audit_store import (
    auth_events,
    get_engine,
    get_admin_analytics,
    record_analytics_event,
    record_login,
    update_analytics_consent,
)


def test_login_session_and_consented_usage_are_audited(tmp_path):
    database = tmp_path / "auth.sqlite"
    record_login(
        email="analyst@example.com",
        oidc_subject="subject-1",
        display_name="Analyst",
        role="admin",
        session_id="session-1",
        ip_prefix="203.0.113.0/24",
        user_agent="browser-test",
        analytics_consent=True,
        path=database,
    )
    record_analytics_event(
        session_id="session-1",
        email="analyst@example.com",
        event_type="view",
        view="dashboard",
        dashboard="momentum",
        path=database,
    )

    report = get_admin_analytics(days=30, path=database)

    assert report["summary"]["users"] == 1
    assert report["summary"]["sessions"] == 1
    assert report["summary"]["consented_sessions"] == 1
    assert report["sessions"][0]["ip_prefix"] == "203.0.113.0/24"
    assert report["top_views"][0]["view"] == "dashboard"


def test_revoking_consent_scrubs_ip_and_deletes_activity(tmp_path):
    database = tmp_path / "auth.sqlite"
    record_login(
        email="analyst@example.com",
        oidc_subject="subject-1",
        display_name="Analyst",
        role="user",
        session_id="session-1",
        ip_prefix="203.0.113.0/24",
        user_agent="browser-test",
        analytics_consent=True,
        path=database,
    )
    record_analytics_event(
        session_id="session-1",
        email="analyst@example.com",
        event_type="view",
        view="dashboard",
        path=database,
    )

    assert update_analytics_consent(
        session_id="session-1",
        email="analyst@example.com",
        enabled=False,
        path=database,
    )
    report = get_admin_analytics(days=30, path=database)

    assert report["summary"]["consented_sessions"] == 0
    assert report["sessions"][0]["ip_prefix"] is None
    assert report["top_views"] == []
    with get_engine(database).connect() as connection:
        login_ip = connection.execute(auth_events.select()).mappings().one()["ip_prefix"]
    assert login_ip is None