from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Query

from src.api.services.nse_events import NSEFeedUnavailable, get_nse_events

router = APIRouter(tags=["events"])


@router.get("")
def events(
    category: Literal["actions", "announcements", "results"] = Query("actions"),
    search: str | None = Query(None, min_length=1, max_length=100),
    limit: int = Query(50, ge=1, le=100),
):
    try:
        result = get_nse_events(category)
    except NSEFeedUnavailable as exc:
        raise HTTPException(
            status_code=503,
            detail={"code": "nse_feed_unavailable", "message": str(exc)},
        ) from exc

    records = result["events"]
    if search:
        needle = search.casefold()
        records = [
            event for event in records
            if needle in f"{event['title']} {event['description']}".casefold()
        ]
    return {**result, "events": records[:limit], "total": len(records)}