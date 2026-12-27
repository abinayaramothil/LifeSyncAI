"""WhatsApp Business Cloud API webhook verification and HMAC-SHA256 signature validation."""

from __future__ import annotations

import hmac
import logging

from app.config import settings
from app.integrations.base import IntegrationConfigError, IntegrationError
from app.security import verify_hmac_sha256_signature

logger = logging.getLogger("lifesync.integrations.whatsapp.webhook")


def verify_webhook_subscription(
    *,
    mode: str | None,
    verify_token: str | None,
    challenge: str | None,
) -> str:
    """Validate Meta webhook verification handshake (hub.mode, hub.verify_token, hub.challenge)."""
    if not settings.WHATSAPP_VERIFY_TOKEN:
        raise IntegrationConfigError(
            "WHATSAPP_VERIFY_TOKEN is not configured in backend/.env."
        )

    if mode != "subscribe" or not verify_token or not challenge:
        raise IntegrationError(
            "Invalid WhatsApp webhook verification parameters.",
            status_code=403,
        )

    if not hmac.compare_digest(verify_token, settings.WHATSAPP_VERIFY_TOKEN):
        logger.warning("Rejected WhatsApp webhook verification due to token mismatch.")
        raise IntegrationError(
            "WhatsApp webhook verify token mismatch.",
            status_code=403,
        )

    logger.info("Verified WhatsApp Business Cloud API webhook subscription.")
    return challenge


def validate_webhook_signature(payload_bytes: bytes, signature_header: str | None) -> bool:
    """Verify Meta X-Hub-Signature-256 header when WHATSAPP_APP_SECRET is configured."""
    if not settings.WHATSAPP_APP_SECRET:
        if settings.APP_ENV == "production":
            raise IntegrationError(
                "WHATSAPP_APP_SECRET must be configured in production to verify webhook signatures.",
                status_code=403,
            )
        logger.warning(
            "WHATSAPP_APP_SECRET not set; skipping X-Hub-Signature-256 verification in development mode."
        )
        return False

    if not verify_hmac_sha256_signature(
        payload_bytes,
        signature_header,
        settings.WHATSAPP_APP_SECRET,
    ):
        logger.warning("Rejected WhatsApp webhook request due to invalid X-Hub-Signature-256.")
        raise IntegrationError(
            "Invalid WhatsApp webhook signature (X-Hub-Signature-256).",
            status_code=403,
        )

    return True
