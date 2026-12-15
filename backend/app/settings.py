"""Environment-based configuration for the CompactAI backend.

All deployment-specific values (paths, URLs, tokens) come from environment
variables or a local ``.env`` file. Nothing secret is hardcoded. The defaults are
safe for a single developer laptop: loopback host, agent disabled, no
cancellation without a configured Job Gateway.
"""

from __future__ import annotations

import ipaddress
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]

AppMode = Literal["local", "development", "live"]
AgentMode = Literal["disabled", "direct", "http", "file", "dev"]
GatewayMode = Literal["disabled", "direct"]


def _alias(*names: str) -> AliasChoices:
    """Accept both the plain name and the ``COMPACTAI_``-prefixed name."""
    choices: list[str] = []
    for name in names:
        choices.extend([name, f"COMPACTAI_{name}"])
    return AliasChoices(*choices)


class Settings(BaseSettings):
    """Backend settings. Field names map to the environment variables in .env.example."""

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", populate_by_name=True
    )

    mode: AppMode = Field("local", validation_alias=AliasChoices("COMPACTAI_MODE", "MODE"))
    team_dir: Path = Field(REPO_ROOT, validation_alias=_alias("TEAM_DIR"))
    # NC_RUNS_DIR / NC_TEMPLATES_DIR are the names used by neuralcompact/ (team skeleton).
    runs_dir: Path | None = Field(None, validation_alias=AliasChoices(*_alias("RUNS_DIR").choices, "NC_RUNS_DIR"))
    device_templates_dir: Path | None = Field(
        None, validation_alias=AliasChoices(*_alias("DEVICE_TEMPLATES_DIR").choices, "NC_TEMPLATES_DIR")
    )
    jobs_db_path: Path | None = Field(None, validation_alias=_alias("JOBS_DB_PATH"))

    api_host: str = Field("127.0.0.1", validation_alias=_alias("API_HOST"))
    api_port: int = Field(8000, ge=1, le=65535, validation_alias=_alias("API_PORT"))
    api_base_url: str = Field("http://127.0.0.1:8000", validation_alias=_alias("API_BASE_URL"))
    api_token: SecretStr | None = Field(None, validation_alias=_alias("API_TOKEN"))
    local_user: str = Field("ah", pattern=r"^[a-z]{2,8}$", validation_alias=_alias("LOCAL_USER"))

    agent_mode: AgentMode = Field("disabled", validation_alias=_alias("AGENT_MODE"))
    agent_module: str = Field(
        "backend.app.agent.orchestrator",
        pattern=r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*$",
        validation_alias=_alias("AGENT_MODULE"),
    )
    agent_base_url: str | None = Field(None, validation_alias=_alias("AGENT_BASE_URL"))
    agent_inbox_dir: Path | None = Field(None, validation_alias=_alias("AGENT_INBOX_DIR"))
    agent_outbox_dir: Path | None = Field(None, validation_alias=_alias("AGENT_OUTBOX_DIR"))
    agent_timeout_s: float = Field(120.0, gt=0, le=900, validation_alias=_alias("AGENT_TIMEOUT_S"))
    agent_poll_interval_s: float = Field(1.0, ge=0.05, le=10, validation_alias=_alias("AGENT_POLL_INTERVAL_S"))

    gateway_mode: GatewayMode = Field("disabled", validation_alias=_alias("GATEWAY_MODE"))

    allowed_origins: list[str] = Field(
        default_factory=lambda: ["http://127.0.0.1:8501", "http://localhost:8501"],
        validation_alias=_alias("ALLOWED_ORIGINS"),
    )
    backup_destination: Path | None = Field(None, validation_alias=_alias("BACKUP_DESTINATION"))

    max_request_bytes: int = Field(64 * 1024, ge=1024, le=4 * 1024 * 1024)
    max_json_bytes: int = Field(8 * 1024 * 1024, ge=1024)
    max_jsonl_bytes: int = Field(16 * 1024 * 1024, ge=1024)
    max_csv_rows: int = Field(200_000, ge=10)
    run_cache_ttl_s: float = Field(2.0, ge=0, le=60)

    @field_validator("allowed_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            text = value.strip()
            if text.startswith("["):
                return value  # JSON list, parsed by pydantic-settings
            return [item.strip() for item in text.split(",") if item.strip()]
        return value

    @field_validator("allowed_origins")
    @classmethod
    def _no_wildcard(cls, value: list[str]) -> list[str]:
        if "*" in value:
            raise ValueError("ALLOWED_ORIGINS must list explicit origins; '*' is not allowed")
        return value

    @model_validator(mode="after")
    def _derive_and_check(self) -> Settings:
        team = self.team_dir
        if self.runs_dir is None:
            self.runs_dir = team / "runs"
        if self.device_templates_dir is None:
            self.device_templates_dir = team / "device_templates"
        if self.jobs_db_path is None:
            self.jobs_db_path = team / "slurm" / "jobs.db"
        if self.agent_inbox_dir is None:
            self.agent_inbox_dir = team / "agent" / "inbox"
        if self.agent_outbox_dir is None:
            self.agent_outbox_dir = team / "agent" / "outbox"
        if self.agent_mode == "dev" and self.mode != "development":
            raise ValueError("AGENT_MODE=dev is only permitted when COMPACTAI_MODE=development")
        if self.agent_mode == "http" and not self.agent_base_url:
            raise ValueError("AGENT_MODE=http requires AGENT_BASE_URL")
        if not _is_loopback(self.api_host) and self.api_token is None:
            raise ValueError(
                "API_HOST is not a loopback address: a shared deployment requires API_TOKEN "
                "(CORS is not authentication)"
            )
        return self

    # Convenience accessors with non-optional types -------------------------------
    @property
    def runs_path(self) -> Path:
        assert self.runs_dir is not None
        return self.runs_dir

    @property
    def templates_path(self) -> Path:
        assert self.device_templates_dir is not None
        return self.device_templates_dir

    @property
    def jobs_db(self) -> Path:
        assert self.jobs_db_path is not None
        return self.jobs_db_path


def _is_loopback(host: str) -> bool:
    if host in {"localhost", ""}:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Settings singleton used by the default dependency wiring."""
    return Settings()
