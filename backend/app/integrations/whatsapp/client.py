"""WhatsApp Business Cloud API client for configuration health and Graph API metadata."""

from __future__ import annotations

from typing import Any

import httpx

from app.config import settings
from app.integrations.base import (
    ExternalAPIError,
    IntegrationConfigError,
    ResilientHttpClient,
)


class WhatsAppCloudClient:
    """Thin client for Meta WhatsApp Business Cloud API."""

    def __init__(self, http_client: httpx.Client | None = None, backoff_base: float = 0.5) -> None:
        self.http = ResilientHttpClient(
            provider="whatsapp",
            http_client=http_client,
            backoff_base=backoff_base,
        )

    @property
    def base_url(self) -> str:
        return f"https://graph.facebook.com/{settings.WHATSAPP_API_VERSION}"

    def get_phone_number_info(self) -> dict[str, Any]:
        """Verify Cloud API access token & phone number ID against Meta Graph API."""
        if not settings.WHATSAPP_ACCESS_TOKEN or not settings.WHATSAPP_PHONE_NUMBER_ID:
            raise IntegrationConfigError(
                "WHATSAPP_ACCESS_TOKEN and WHATSAPP_PHONE_NUMBER_ID are required to query Meta Graph API."
            )
        resp = self.http.request(
            "GET",
            f"{self.base_url}/{settings.WHATSAPP_PHONE_NUMBER_ID}",
            headers={"Authorization": f"Bearer {settings.WHATSAPP_ACCESS_TOKEN}"},
            params={"fields": "display_phone_number,verified_name,quality_rating"},
        )
        if resp.status_code != 200:
            raise ExternalAPIError(
                f"WhatsApp Cloud API verification failed (HTTP {resp.status_code}).",
                status_code=502,
            )
        return resp.json()
