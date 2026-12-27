"""Google Calendar REST API v3 client with pagination and incremental syncToken support."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from app.integrations.base import (
    AuthenticationRequiredError,
    ExternalAPIError,
    ResilientHttpClient,
)

CALENDAR_API_BASE = "https://www.googleapis.com/calendar/v3"


class CalendarSyncTokenExpiredError(Exception):
    """Raised when Google Calendar returns 410 Gone for an invalidated syncToken."""


class GoogleCalendarClient:
    """Thin, testable REST client for Google Calendar API v3."""

    def __init__(self, http_client: httpx.Client | None = None, backoff_base: float = 0.5) -> None:
        self.http = ResilientHttpClient(
            provider="calendar",
            http_client=http_client,
            backoff_base=backoff_base,
        )

    def _headers(self, access_token: str) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {access_token}",
            "Accept": "application/json",
        }

    def _handle_response(
        self,
        resp: httpx.Response,
        *,
        allow_sync_410: bool = False,
    ) -> dict[str, Any]:
        if resp.status_code == 200:
            return resp.json()
        if resp.status_code == 401:
            raise AuthenticationRequiredError(
                "Google Calendar access token expired or revoked. Please reconnect Calendar."
            )
        if resp.status_code == 410 and allow_sync_410:
            raise CalendarSyncTokenExpiredError("Google Calendar syncToken expired.")
        if resp.status_code == 403:
            msg = self._extract_error_message(resp)
            if "insufficient" in msg.lower() or "scope" in msg.lower():
                raise AuthenticationRequiredError(
                    f"Google Calendar permission denied ({msg}). Please reconnect Calendar."
                )
            if "rate" in msg.lower() or "quota" in msg.lower():
                raise ExternalAPIError(
                    f"Google Calendar API rate limit reached ({msg}).",
                    status_code=429,
                )
            raise ExternalAPIError(f"Google Calendar API forbidden: {msg}", status_code=403)
        if resp.status_code == 429:
            raise ExternalAPIError(
                "Google Calendar API rate limit exceeded. Please try again shortly.",
                status_code=429,
            )
        msg = self._extract_error_message(resp)
        raise ExternalAPIError(f"Google Calendar API error ({resp.status_code}): {msg}", status_code=502)

    def get_primary_calendar(self, access_token: str) -> dict[str, Any]:
        resp = self.http.request(
            "GET",
            f"{CALENDAR_API_BASE}/calendars/primary",
            headers=self._headers(access_token),
        )
        return self._handle_response(resp)

    def list_events_paginated(
        self,
        access_token: str,
        *,
        sync_token: str | None = None,
        max_total: int = 100,
        lookback_days: int = 30,
    ) -> tuple[list[dict[str, Any]], str | None]:
        """List calendar events across pages, returning (events, next_sync_token)."""
        events: list[dict[str, Any]] = []
        page_token: str | None = None
        next_sync_token: str | None = None

        while len(events) < max_total:
            params: dict[str, Any] = {
                "maxResults": min(100, max_total - len(events)),
                "showDeleted": "true",
            }
            if sync_token:
                params["syncToken"] = sync_token
            else:
                params["singleEvents"] = "true"
                time_min = (datetime.now(timezone.utc) - timedelta(days=lookback_days)).isoformat()
                params["timeMin"] = time_min

            if page_token:
                params["pageToken"] = page_token

            resp = self.http.request(
                "GET",
                f"{CALENDAR_API_BASE}/calendars/primary/events",
                headers=self._headers(access_token),
                params=params,
            )
            data = self._handle_response(resp, allow_sync_410=bool(sync_token))
            items = data.get("items") or []
            events.extend(items)

            if data.get("nextSyncToken"):
                next_sync_token = str(data["nextSyncToken"])

            page_token = data.get("nextPageToken")
            if not page_token:
                break

        return events[:max_total], next_sync_token

    @staticmethod
    def _extract_error_message(response: httpx.Response) -> str:
        try:
            data = response.json()
            if isinstance(data, dict):
                err = data.get("error")
                if isinstance(err, dict):
                    return str(err.get("message") or err)
                if err:
                    return str(err)
        except Exception:
            pass
        return response.text[:200] or f"HTTP {response.status_code}"
