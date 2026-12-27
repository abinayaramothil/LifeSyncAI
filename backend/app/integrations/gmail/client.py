"""Gmail REST API v1 client with pagination, incremental history, and rate-limit handling."""

from __future__ import annotations

import logging
from typing import Any

import httpx

from app.integrations.base import (
    AuthenticationRequiredError,
    ExternalAPIError,
    ResilientHttpClient,
)

logger = logging.getLogger("lifesync.integrations.gmail.client")

GMAIL_API_BASE = "https://gmail.googleapis.com/gmail/v1/users/me"


class GmailHistoryExpiredError(Exception):
    """Raised when Gmail reports 404 for an expired startHistoryId."""


class GmailClient:
    """Thin, testable REST client for Gmail API v1."""

    def __init__(self, http_client: httpx.Client | None = None, backoff_base: float = 0.5) -> None:
        self.http = ResilientHttpClient(
            provider="gmail",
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
        allow_history_404: bool = False,
    ) -> dict[str, Any]:
        if resp.status_code == 200:
            return resp.json()
        if resp.status_code == 401:
            raise AuthenticationRequiredError(
                "Gmail access token expired or revoked. Re-authentication required."
            )
        if resp.status_code == 403:
            msg = self._extract_error_message(resp)
            if "insufficient" in msg.lower() or "scope" in msg.lower():
                raise AuthenticationRequiredError(
                    f"Gmail permission denied ({msg}). Please reconnect Gmail."
                )
            if "rate" in msg.lower() or "quota" in msg.lower():
                raise ExternalAPIError(
                    f"Gmail API rate limit reached ({msg}). Please retry shortly.",
                    status_code=429,
                )
            raise ExternalAPIError(f"Gmail API forbidden: {msg}", status_code=403)
        if resp.status_code == 404 and allow_history_404:
            raise GmailHistoryExpiredError("Gmail history cursor expired.")
        if resp.status_code == 429:
            raise ExternalAPIError(
                "Gmail API rate limit exceeded. Please try again in a few moments.",
                status_code=429,
            )
        msg = self._extract_error_message(resp)
        raise ExternalAPIError(f"Gmail API error ({resp.status_code}): {msg}", status_code=502)

    def get_profile(self, access_token: str) -> dict[str, Any]:
        """Fetch authenticated Gmail profile (emailAddress, historyId)."""
        resp = self.http.request(
            "GET",
            f"{GMAIL_API_BASE}/profile",
            headers=self._headers(access_token),
        )
        return self._handle_response(resp)

    def list_messages_paginated(
        self,
        access_token: str,
        *,
        max_total: int = 50,
        page_size: int = 25,
        query: str | None = None,
    ) -> list[dict[str, str]]:
        """List message stubs ({id, threadId}) across pages up to max_total."""
        collected: list[dict[str, str]] = []
        page_token: str | None = None

        while len(collected) < max_total:
            remaining = max_total - len(collected)
            params: dict[str, Any] = {"maxResults": min(page_size, remaining)}
            if page_token:
                params["pageToken"] = page_token
            if query:
                params["q"] = query

            resp = self.http.request(
                "GET",
                f"{GMAIL_API_BASE}/messages",
                headers=self._headers(access_token),
                params=params,
            )
            data = self._handle_response(resp)
            messages = data.get("messages") or []
            collected.extend(messages)

            page_token = data.get("nextPageToken")
            if not page_token or not messages:
                break

        return collected[:max_total]

    def list_history_paginated(
        self,
        access_token: str,
        *,
        start_history_id: str,
        max_total: int = 100,
    ) -> tuple[list[dict[str, str]], str | None]:
        """Fetch incrementally added messages since start_history_id."""
        added_stubs: list[dict[str, str]] = []
        seen_ids: set[str] = set()
        page_token: str | None = None
        latest_history_id: str | None = None

        while len(added_stubs) < max_total:
            params: dict[str, Any] = {
                "startHistoryId": start_history_id,
                "historyTypes": "messageAdded",
                "maxResults": 100,
            }
            if page_token:
                params["pageToken"] = page_token

            resp = self.http.request(
                "GET",
                f"{GMAIL_API_BASE}/history",
                headers=self._headers(access_token),
                params=params,
            )
            data = self._handle_response(resp, allow_history_404=True)
            if data.get("historyId"):
                latest_history_id = str(data["historyId"])

            for record in data.get("history") or []:
                for item in record.get("messagesAdded") or []:
                    msg = item.get("message") or {}
                    msg_id = msg.get("id")
                    if msg_id and msg_id not in seen_ids:
                        seen_ids.add(msg_id)
                        added_stubs.append(
                            {
                                "id": str(msg_id),
                                "threadId": str(msg.get("threadId") or msg_id),
                            }
                        )
                        if len(added_stubs) >= max_total:
                            break

            page_token = data.get("nextPageToken")
            if not page_token:
                break

        return added_stubs, latest_history_id

    def get_message(self, access_token: str, message_id: str) -> dict[str, Any]:
        """Fetch a single Gmail message with full MIME payload."""
        resp = self.http.request(
            "GET",
            f"{GMAIL_API_BASE}/messages/{message_id}",
            headers=self._headers(access_token),
            params={"format": "full"},
        )
        return self._handle_response(resp)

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
