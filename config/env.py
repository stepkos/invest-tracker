"""Typed interface for every environment variable the app reads.

This is the single place to look up, add or document configuration. Values come from
the process environment first, then from a `.env` file in the project root, then from the
defaults below. The README table shows each variable on every layer. Field names
map to upper-case variable names (`database_url` -> `DATABASE_URL`).
"""

from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent

type CommaList = Annotated[list[str], NoDecode]


class AppSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
    )

    secret_key: SecretStr = Field(description="Django SECRET_KEY; long and random in production.")
    database_url: str = Field(
        description="Database URL, e.g. postgres://user:pass@postgres:5432/invest_tracker.",
    )
    debug: bool = Field(
        default=False,
        description="Development mode: detailed error pages and no HTTPS-only cookies.",
    )
    allowed_hosts: CommaList = Field(
        default=["localhost", "127.0.0.1"],
        description="Comma-separated host names the app may serve.",
    )
    csrf_trusted_origins: CommaList = Field(
        default=[],
        description="Comma-separated origins for HTTPS forms, e.g. https://invest.example.com.",
    )
    secure_ssl_redirect: bool = Field(
        default=True,
        description="Redirect HTTP to HTTPS when DEBUG is off.",
    )
    secure_hsts_seconds: int = Field(
        default=0,
        ge=0,
        description="HSTS max-age when DEBUG is off; 0 disables HSTS.",
    )
    coingecko_api_key: SecretStr | None = Field(
        default=None,
        description="Optional CoinGecko Demo API key; prices are fetched keyless without it.",
    )
    celery_broker_url: str = Field(
        default="redis://localhost:6379/0",
        description="Celery broker (Redis) URL; use host `redis` inside Docker Compose.",
    )
    flower_url: str | None = Field(
        default=None,
        description="Flower URL for the admin sidebar link, e.g. http://localhost:5555.",
    )
    fetch_prices_on_startup: bool = Field(
        default=False,
        description=(
            "Queue fetch_prices when the server starts and the last daily sync was missed; "
            "off by default everywhere; set True to turn it on."
        ),
    )
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] | None = Field(
        default=None,
        description="Root logger level; overrides `[tool.logging] level` in pyproject.toml.",
    )

    @field_validator("allowed_hosts", "csrf_trusted_origins", mode="before")
    @classmethod
    def split_comma_list(cls, value: object) -> object:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value
