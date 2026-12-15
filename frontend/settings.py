"""Frontend settings (environment variables / .env). No secrets are displayed."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ASSETS = Path(__file__).resolve().parent / "assets"


class FrontendSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    api_base_url: str = Field("http://127.0.0.1:8000", validation_alias=AliasChoices("API_BASE_URL", "COMPACTAI_API_BASE_URL"))
    api_token: SecretStr | None = Field(None, validation_alias=AliasChoices("API_TOKEN", "COMPACTAI_API_TOKEN"))
    user: str = Field("ah", validation_alias=AliasChoices("COMPACTAI_LOCAL_USER", "LOCAL_USER"))
    poll_interval_s: float = Field(5.0, ge=2.0, le=60.0, validation_alias=AliasChoices("COMPACTAI_POLL_INTERVAL_S", "POLL_INTERVAL_S"))
    request_timeout_s: float = Field(10.0, ge=1.0, le=120.0)
    chat_timeout_s: float = Field(150.0, ge=5.0, le=900.0)


@lru_cache(maxsize=1)
def get_frontend_settings() -> FrontendSettings:
    return FrontendSettings()
