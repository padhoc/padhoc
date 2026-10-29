"""Runtime configuration, read from ``PADHOC_*`` environment variables (or a ``.env`` file).

Only two things are hard requirements: a Postgres URL and an S3-compatible bucket. Everything
else has a sensible default so ``docker compose up`` works without any account at a third
party. See docs/configuration.md for the full reference.
"""

from __future__ import annotations

import base64
from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="PADHOC_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- core -------------------------------------------------------------------------
    database_url: str = Field(description="postgresql://user:pass@host:5432/db (plain Postgres)")
    master_key: SecretStr = Field(
        description="base64 of 32 random bytes; generate with `padhoc-server keygen`"
    )
    base_url: str = Field(
        default="http://localhost:8000", description="Public URL of API + console"
    )
    environment: Literal["development", "production", "test"] = "development"
    log_level: str = "INFO"

    # --- object storage (S3 API) ------------------------------------------------------
    s3_endpoint: str = Field(
        description="e.g. https://ams3.digitaloceanspaces.com or http://minio:9000"
    )
    s3_region: str = "us-east-1"
    s3_bucket: str
    s3_access_key: str
    s3_secret_key: SecretStr
    s3_path_style: bool = Field(
        default=False, description="Path-style addressing (MinIO, some providers)"
    )
    s3_public_endpoint: str | None = Field(
        default=None,
        description="Endpoint used in presigned URLs when it differs from s3_endpoint (docker, private networks)",
    )
    presign_ttl_seconds: int = Field(
        default=900, ge=60, le=3600, description="Lifetime of grant download URLs"
    )
    delivery_presign_ttl_seconds: int = Field(default=6 * 3600, ge=300, le=24 * 3600)
    carry_grant_ttl_seconds: int = Field(
        default=900,
        ge=60,
        le=3600,
        description="How long a delivery grant can be redeemed after an agent asks for it",
    )
    carry_grants_per_delivery: int = Field(
        default=5, ge=1, le=50, description="Delivery grants an agent may request per delivery"
    )

    # --- policy defaults --------------------------------------------------------------
    default_ttl_days: int = Field(default=7, ge=1)
    max_ttl_days: int = Field(default=30, ge=1)
    default_max_rows: int = Field(default=1_000_000, ge=1)
    k_anonymity: int = Field(
        default=100, ge=1, description="Below this many rows reports carry counts only"
    )
    audit_retention_days: int = Field(default=730, ge=30)
    preview_sample_rows: int = Field(default=10_000, ge=100)
    rate_limit_previews_per_hour: int = Field(default=120, ge=1)
    rate_limit_snapshots_per_hour: int = Field(default=30, ge=1)
    export_chunk_rows: int = Field(default=50_000, ge=1_000)
    export_part_rows: int = Field(
        default=250_000, ge=10_000, description="Rows per Parquet part file"
    )
    default_statement_timeout_ms: int = Field(default=120_000, ge=1_000)

    # --- sessions / login -------------------------------------------------------------
    session_ttl_hours: int = Field(default=24 * 14, ge=1)
    secure_cookies: bool = False
    magic_link_ttl_minutes: int = Field(default=15, ge=1)
    setup_token_ttl_hours: int = Field(default=24, ge=1)

    # --- e-mail (optional) ------------------------------------------------------------
    smtp_url: SecretStr | None = Field(
        default=None, description="smtp://user:pass@host:587?starttls=true"
    )
    resend_api_key: SecretStr | None = None
    email_from: str = "Padhoc <padhoc@localhost>"

    # --- console ----------------------------------------------------------------------
    console_dir: str | None = Field(
        default=None, description="Directory with the built console (index.html)"
    )
    cors_origins: list[str] = Field(default_factory=list)

    @field_validator("database_url")
    @classmethod
    def _plain_postgres_url(cls, value: str) -> str:
        if value.startswith("postgres://"):
            value = "postgresql://" + value[len("postgres://") :]
        if not value.startswith("postgresql://") and not value.startswith("postgresql+"):
            raise ValueError("PADHOC_DATABASE_URL must start with postgresql://")
        return value

    @property
    def sqlalchemy_url(self) -> str:
        url = self.database_url
        if url.startswith("postgresql://"):
            return "postgresql+psycopg://" + url[len("postgresql://") :]
        return url

    @property
    def psycopg_url(self) -> str:
        """URL usable by psycopg / procrastinate (no SQLAlchemy driver suffix)."""
        url = self.database_url
        if url.startswith("postgresql+psycopg://"):
            return "postgresql://" + url[len("postgresql+psycopg://") :]
        return url

    @property
    def master_key_bytes(self) -> bytes:
        raw = base64.b64decode(self.master_key.get_secret_value(), validate=True)
        if len(raw) != 32:
            raise ValueError("PADHOC_MASTER_KEY must decode to exactly 32 bytes")
        return raw

    @property
    def email_enabled(self) -> bool:
        return bool(self.smtp_url or self.resend_api_key)

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()  # values come from the environment


def reset_settings_cache() -> None:
    get_settings.cache_clear()
