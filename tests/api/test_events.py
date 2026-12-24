from __future__ import annotations

from fastapi.testclient import TestClient

from src.api.main import app
from src.api.routers import events as events_router
from src.api.services.nse_events import NSEFeedUnavailable, parse_nse_feed


def test_corporate_action_parser_keeps_ex_date_and_publication_time():
    feed = b"""<?xml version='1.0'?>
    <rss version='2.0'><channel><item>
      <title>Can Fin Homes Limited - Ex-Date: 29-Dec-2026</title>
      <link>https://www.nseindia.com/companies-listing/corporate-filings-actions</link>
      <description>SERIES:EQ | PURPOSE:INTERIM DIVIDEND - RS 8.50 | RECORD DATE:29-Dec-2026</description>
      <pubDate>24-Dec-2026 06:12:19</pubDate>
    </item></channel></rss>"""

    event = parse_nse_feed(feed, "actions")[0]

    assert event["source"] == "National Stock Exchange of India"
    assert event["event_date_label"] == "Ex-Date"
    assert event["event_date"].startswith("2026-12-29")
    assert event["published_at"].startswith("2026-12-24T06:12:19")


def test_results_feed_includes_only_results_and_uses_meeting_date():
    feed = b"""<rss version='2.0'><channel>
    <item><title>Infosys Limited</title><link>https://nsearchives.nseindia.in/file.pdf</link>
      <description>Financial Results | Meeting Date: 13-Jan-2027</description>
      <pubDate>24-Dec-2026 15:22:34</pubDate></item>
    <item><title>Company Update</title><link>https://www.nseindia.in/</link>
      <description>Other business matters | Meeting Date: 14-Jan-2027</description>
      <pubDate>24-Dec-2026 15:30:00</pubDate></item>
    </channel></rss>"""

    events = parse_nse_feed(feed, "results")

    assert len(events) == 1
    assert events[0]["event_date_label"] == "Meeting Date"
    assert events[0]["event_date"].startswith("2027-01-13")


def test_feed_rejects_xml_entity_declarations():
    feed = b"<!DOCTYPE rss [<!ENTITY x 'unsafe'>]><rss><channel /></rss>"

    try:
        parse_nse_feed(feed, "actions")
    except NSEFeedUnavailable as exc:
        assert "prohibited XML declaration" in str(exc)
    else:
        raise AssertionError("Feed parser must reject entity declarations")


def test_events_api_filters_search_and_reports_source(monkeypatch):
    monkeypatch.setattr(events_router, "get_nse_events", lambda category: {
        "events": [
            {"title": "Dividend declared", "description": "RELIANCE", "link": None},
            {"title": "Board update", "description": "TCS", "link": None},
        ],
        "source": "National Stock Exchange of India",
        "source_url": "https://www.nseindia.in/companies-listing/corporate-filings-actions",
        "fetched_at": "2026-12-24T12:00:00+00:00",
        "stale": False,
    })

    response = TestClient(app).get("/api/events?category=actions&search=dividend")

    assert response.status_code == 200
    assert response.json()["total"] == 1
    assert response.json()["events"][0]["title"] == "Dividend declared"
    assert response.json()["source"] == "National Stock Exchange of India"


def test_events_api_returns_service_unavailable_when_feed_has_no_cache(monkeypatch):
    def unavailable(category: str):
        raise NSEFeedUnavailable("NSE event feed is temporarily unavailable")

    monkeypatch.setattr(events_router, "get_nse_events", unavailable)

    response = TestClient(app).get("/api/events?category=actions")

    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "nse_feed_unavailable"