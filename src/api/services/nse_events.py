from __future__ import annotations

import hashlib
import re
import threading
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urlparse

import requests

NSE_SOURCE = "National Stock Exchange of India"
NSE_TZ = timezone(timedelta(hours=5, minutes=30))
FEED_URLS = {
    "actions": "https://nsearchives.nseindia.in/content/RSS/Corporate_action.xml",
    "announcements": "https://nsearchives.nseindia.in/content/RSS/Online_announcements.xml",
    "results": "https://nsearchives.nseindia.in/content/RSS/Board_Meetings.xml",
}
FEED_PAGE_URLS = {
    "actions": "https://www.nseindia.in/companies-listing/corporate-filings-actions",
    "announcements": "https://www.nseindia.in/companies-listing/corporate-filings-announcements",
    "results": "https://www.nseindia.in/companies-listing/corporate-filings-board-meetings",
}
CACHE_TTL_SECONDS = 300
MAX_FEED_BYTES = 4 * 1024 * 1024
_NSE_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/rss+xml, application/xml, text/xml",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nseindia.in/",
}
_NSE_TZ_LABEL = "Asia/Kolkata"
_DATE_FIELDS = re.compile(r"(Meeting Date|Ex-Date|Record Date)\s*:\s*([0-9]{1,2}-[A-Za-z]{3}-[0-9]{4})", re.I)


class NSEFeedUnavailable(RuntimeError):
    pass


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        if data.strip():
            self.parts.append(data.strip())


def _plain_text(value: str | None) -> str:
    if not value:
        return ""
    parser = _TextExtractor()
    parser.feed(value)
    return " ".join(parser.parts).strip()


def _parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError, OverflowError):
        parsed = None
    if parsed is None:
        for date_format in ("%d-%b-%Y %H:%M:%S", "%d-%b-%Y"):
            try:
                parsed = datetime.strptime(value.strip(), date_format)
                break
            except ValueError:
                continue
    if parsed is None:
        return None
    return parsed.replace(tzinfo=NSE_TZ) if parsed.tzinfo is None else parsed


def _safe_source_link(value: str | None) -> str | None:
    if not value:
        return None
    parsed = urlparse(value.strip())
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not (
        host == "nseindia.in"
        or host.endswith(".nseindia.in")
        or host == "nseindia.com"
        or host.endswith(".nseindia.com")
    ):
        return None
    return value.strip()


def _event_date(category: str, title: str, description: str) -> tuple[datetime | None, str | None]:
    title_match = re.search(r"Ex-Date\s*:\s*([0-9]{1,2}-[A-Za-z]{3}-[0-9]{4})", title, re.I)
    if category == "actions" and title_match:
        return _parse_datetime(title_match.group(1)), "Ex-Date"
    match = _DATE_FIELDS.search(description)
    if not match:
        return None, None
    field, date_text = match.groups()
    if category == "results" and field.casefold() != "meeting date":
        return None, None
    return _parse_datetime(date_text), field


def _item_text(item: ET.Element, tag: str) -> str:
    child = item.find(tag)
    return _plain_text(child.text if child is not None else None)


def parse_nse_feed(xml_content: bytes, category: str) -> list[dict[str, Any]]:
    if category not in FEED_URLS:
        raise ValueError(f"Unsupported NSE feed category: {category}")
    if re.search(rb"<!\s*(?:DOCTYPE|ENTITY)\b", xml_content, re.I):
        raise NSEFeedUnavailable("NSE RSS document contains a prohibited XML declaration")
    try:
        root = ET.fromstring(xml_content)
    except ET.ParseError as exc:
        raise NSEFeedUnavailable("NSE returned an unreadable RSS document") from exc

    items: list[dict[str, Any]] = []
    for item in root.findall("./channel/item"):
        title = _item_text(item, "title")
        description = _item_text(item, "description")
        link = _safe_source_link(_item_text(item, "link"))
        published = _parse_datetime(_item_text(item, "pubDate"))
        if category == "results" and "financial result" not in f"{title} {description}".casefold():
            continue
        guid = _item_text(item, "guid")
        identity = guid or f"{link or ''}|{title}|{published.isoformat() if published else ''}"
        event_date, event_date_label = _event_date(category, title, description)
        items.append({
            "id": hashlib.sha256(identity.encode("utf-8")).hexdigest()[:24],
            "category": category,
            "title": title or "NSE filing",
            "description": description,
            "link": link,
            "published_at": published.isoformat() if published else None,
            "event_date": event_date.isoformat() if event_date else None,
            "event_date_label": event_date_label,
            "event_timezone": _NSE_TZ_LABEL if event_date else None,
            "source": NSE_SOURCE,
        })
    items.sort(
        key=lambda event: event["event_date"] or event["published_at"] or "",
        reverse=category != "results",
    )
    return items


@dataclass
class _CachedFeed:
    events: list[dict[str, Any]]
    fetched_at: datetime
    expires_monotonic: float


_CACHE: dict[str, _CachedFeed] = {}
_CACHE_LOCK = threading.RLock()


def get_nse_events(category: str) -> dict[str, Any]:
    if category not in FEED_URLS:
        raise ValueError(f"Unsupported NSE feed category: {category}")
    with _CACHE_LOCK:
        cached = _CACHE.get(category)
        if cached and cached.expires_monotonic > time.monotonic():
            return {
                "events": cached.events,
                "source": NSE_SOURCE,
                "source_url": FEED_PAGE_URLS[category],
                "fetched_at": cached.fetched_at.isoformat(),
                "stale": False,
            }
        try:
            response = requests.get(
                FEED_URLS[category],
                headers=_NSE_HEADERS,
                timeout=(4, 10),
            )
            response.raise_for_status()
            if len(response.content) > MAX_FEED_BYTES:
                raise NSEFeedUnavailable("NSE RSS response exceeded the size limit")
            events = parse_nse_feed(response.content, category)
        except (requests.RequestException, NSEFeedUnavailable) as exc:
            if cached:
                return {
                    "events": cached.events,
                    "source": NSE_SOURCE,
                    "source_url": FEED_PAGE_URLS[category],
                    "fetched_at": cached.fetched_at.isoformat(),
                    "stale": True,
                }
            raise NSEFeedUnavailable("NSE event feed is temporarily unavailable") from exc

        fetched_at = datetime.now(timezone.utc)
        _CACHE[category] = _CachedFeed(
            events=events,
            fetched_at=fetched_at,
            expires_monotonic=time.monotonic() + CACHE_TTL_SECONDS,
        )
        return {
            "events": events,
            "source": NSE_SOURCE,
            "source_url": FEED_PAGE_URLS[category],
            "fetched_at": fetched_at.isoformat(),
            "stale": False,
        }