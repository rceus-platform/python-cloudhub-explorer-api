"""Core Configuration Module.

Responsibilities:
- Load and validate application settings from environment variables
- Provide a centralized settings object for all modules
- Define default values and configuration for external services

Boundaries:
- Does not handle logic for specific services (delegated to services layer)
"""

import os

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application-wide settings managed via Pydantic and .env."""

    SITE_PASSCODE: str = ""
    DATABASE_URL: str = "sqlite:///./cloudhub.db"
    GOOGLE_CLIENT_ID: str = ""
    GOOGLE_CLIENT_SECRET: str = ""
    GOOGLE_REDIRECT_URI: str = "http://localhost:8000/accounts/google/callback"
    GOOGLE_AUTH_REDIRECT_URI: str = "http://localhost:8000/auth/google/callback"

    # Comma-separated email whitelist for Google login (* = allow any)
    ALLOWED_LOGIN_EMAILS: str = "*"

    # Security keys (will fallback to SITE_PASSCODE if not set)
    SECRET_KEY: str = ""
    FERNET_KEY: str = ""

    # CORS allowed origins
    CORS_ORIGINS: list[str] = ["*"]

    # Directory for per-account Mega session persistence
    MEGA_SESSION_DIR: str = os.path.join(os.path.expanduser("~"), ".mega_sessions")

    # Shared secret for internal service communication
    INTERNAL_SECRET: str = ""

    # Directory for thumbnail storage (dynamically resolved if not set)
    THUMBNAIL_DIR: str = ""

    # Optional legacy fallback MEGA credentials
    MEGA_USERNAME: str = ""
    MEGA_PASSWORD: str = ""

    # Authentication toggle (set to false to disable auth entirely)
    REQUIRE_AUTH: bool = True

    # Toggle for development-only debug mode
    DEBUG: bool = False

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
