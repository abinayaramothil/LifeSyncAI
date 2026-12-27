"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


class Settings:
    APP_NAME: str = "LifeSync AI API"
    APP_VERSION: str = "0.2.0-stage2"
    CURRENT_STAGE: int = 2
    STAGE_NAME: str = "Real Data Source Integrations"
    APP_ENV: str = os.getenv("APP_ENV", "development").strip().lower()

    DATABASE_URL: str = os.getenv(
        "DATABASE_URL",
        f"sqlite:///{(BASE_DIR / 'lifesync.db').as_posix()}",
    )

    CORS_ORIGINS: list[str] = [
        origin.strip()
        for origin in os.getenv(
            "CORS_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173",
        ).split(",")
        if origin.strip()
    ]

    FRONTEND_URL: str = os.getenv("FRONTEND_URL", "http://localhost:5173").rstrip("/")
    BACKEND_PUBLIC_URL: str = os.getenv("BACKEND_PUBLIC_URL", "http://localhost:8000").rstrip("/")

    AUTO_SEED: bool = os.getenv("AUTO_SEED", "true").lower() in ("1", "true", "yes")

    # Security / Encryption
    TOKEN_ENCRYPTION_KEY: str = os.getenv("TOKEN_ENCRYPTION_KEY", "").strip()
    OAUTH_STATE_TTL_SECONDS: int = int(os.getenv("OAUTH_STATE_TTL_SECONDS", "600"))

    # Google OAuth 2.0 (Gmail & Calendar)
    GOOGLE_CLIENT_ID: str = os.getenv("GOOGLE_CLIENT_ID", "").strip()
    GOOGLE_CLIENT_SECRET: str = os.getenv("GOOGLE_CLIENT_SECRET", "").strip()
    GOOGLE_GMAIL_REDIRECT_URI: str = os.getenv(
        "GOOGLE_GMAIL_REDIRECT_URI",
        f"{BACKEND_PUBLIC_URL}/api/v1/integrations/gmail/callback",
    ).strip()
    GOOGLE_CALENDAR_REDIRECT_URI: str = os.getenv(
        "GOOGLE_CALENDAR_REDIRECT_URI",
        f"{BACKEND_PUBLIC_URL}/api/v1/integrations/calendar/callback",
    ).strip()

    # Sync limits & HTTP timeouts
    EXTERNAL_HTTP_TIMEOUT_SECONDS: float = float(os.getenv("EXTERNAL_HTTP_TIMEOUT_SECONDS", "20.0"))
    EXTERNAL_HTTP_MAX_RETRIES: int = int(os.getenv("EXTERNAL_HTTP_MAX_RETRIES", "3"))
    GMAIL_SYNC_MAX_MESSAGES: int = int(os.getenv("GMAIL_SYNC_MAX_MESSAGES", "50"))
    CALENDAR_SYNC_MAX_EVENTS: int = int(os.getenv("CALENDAR_SYNC_MAX_EVENTS", "100"))

    # WhatsApp Business Cloud API
    WHATSAPP_VERIFY_TOKEN: str = os.getenv("WHATSAPP_VERIFY_TOKEN", "").strip()
    WHATSAPP_ACCESS_TOKEN: str = os.getenv("WHATSAPP_ACCESS_TOKEN", "").strip()
    WHATSAPP_PHONE_NUMBER_ID: str = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "").strip()
    WHATSAPP_APP_SECRET: str = os.getenv("WHATSAPP_APP_SECRET", "").strip()
    WHATSAPP_API_VERSION: str = os.getenv("WHATSAPP_API_VERSION", "v21.0").strip()

    @property
    def google_oauth_configured(self) -> bool:
        return bool(self.GOOGLE_CLIENT_ID and self.GOOGLE_CLIENT_SECRET)

    @property
    def whatsapp_webhook_configured(self) -> bool:
        return bool(self.WHATSAPP_VERIFY_TOKEN)

    @property
    def whatsapp_cloud_configured(self) -> bool:
        return bool(
            self.WHATSAPP_VERIFY_TOKEN
            and self.WHATSAPP_ACCESS_TOKEN
            and self.WHATSAPP_PHONE_NUMBER_ID
        )


settings = Settings()
