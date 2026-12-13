"""Runtime configuration, read from ``PADHOC_*`` environment variables (or a ``.env`` file).

Two things are hard requirements: a Postgres URL and a master key. Files go to an S3-compatible
bucket, or with ``PADHOC_STORAGE=postgres`` to the database itself (ADR 0014). Everything else
has a sensible default so ``docker compose up`` works without any account at a third party.
See docs/configuration.md for the full reference.
"""

from __future__ import annotations

import base64
import binascii
import ipaddress
from functools import lru_cache
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

KEYGEN_HINT = "generate one with `padhoc-server keygen` or `openssl rand -base64 32`"
# The bucket secret of the quickstart (deploy/docker-compose.yml, .env.example). It is in this
# repository, so it may only guard a bucket that nobody but this machine reaches.
QUICKSTART_S3_SECRET = "padhoc-secret"  # noqa: S105 (a known value, to refuse it)
# The master key deploy/docker-compose.yml falls back to, decoded. Whoever knows it can sign
# file links and open every workspace's keys, so it too may only serve this machine.
QUICKSTART_MASTER_KEY = b"padhoc-quickstart-master-key-001"


def _is_local_endpoint(url: str) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    if host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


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

    # --- object storage -----------------------------------------------------------------
    storage: Literal["s3", "postgres"] = Field(
        default="s3",
        description="Where files live: an S3-compatible bucket, or the database (small installs)",
    )
    s3_endpoint: str | None = Field(
        default=None, description="e.g. https://ams3.digitaloceanspaces.com or http://minio:9000"
    )
    s3_region: str = "us-east-1"
    s3_bucket: str | None = None
    s3_access_key: str | None = None
    s3_secret_key: SecretStr | None = None
    s3_create_bucket: bool = Field(
        default=False,
        description="Create the bucket at start when it is missing (always on outside production)",
    )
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
    rate_limit_deliveries_per_hour: int = Field(default=30, ge=1)
    rate_limit_proposals_per_hour: int = Field(default=10, ge=1)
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
    client_ip_header: str | None = Field(
        default=None,
        description="Header the platform's edge sets to the client address (do-connecting-ip, cf-connecting-ip)",
    )

    # --- single-process mode ----------------------------------------------------------
    run_worker: bool = Field(
        default=False,
        description="Also run the job worker inside the API process (one container in total)",
    )
    worker_concurrency: int = Field(default=2, ge=1, le=16)

    @field_validator("database_url")
    @classmethod
    def _plain_postgres_url(cls, value: str) -> str:
        if value.startswith("postgres://"):
            value = "postgresql://" + value[len("postgres://") :]
        if not value.startswith("postgresql://") and not value.startswith("postgresql+"):
            raise ValueError("PADHOC_DATABASE_URL must start with postgresql://")
        return value

    @field_validator("master_key")
    @classmethod
    def _master_key_is_32_bytes(cls, value: SecretStr) -> SecretStr:
        # Checked at start, not at the first signup, so a deploy without a key fails loudly.
        raw = value.get_secret_value().strip()
        if not raw:
            raise ValueError(f"PADHOC_MASTER_KEY is empty; {KEYGEN_HINT}")
        try:
            decoded = base64.b64decode(raw, validate=True)
        except binascii.Error as exc:
            raise ValueError(f"PADHOC_MASTER_KEY is not base64; {KEYGEN_HINT}") from exc
        if len(decoded) != 32:
            raise ValueError(f"PADHOC_MASTER_KEY must decode to exactly 32 bytes; {KEYGEN_HINT}")
        return SecretStr(raw)

    @model_validator(mode="after")
    def _storage_is_complete(self) -> Settings:
        if self.storage == "s3":
            missing = [
                f"PADHOC_{name.upper()}"
                for name in ("s3_endpoint", "s3_bucket", "s3_access_key", "s3_secret_key")
                if not getattr(self, name)
            ]
            if missing:
                raise ValueError(
                    f"{', '.join(missing)} must be set for S3 storage, "
                    "or set PADHOC_STORAGE=postgres to keep files in the database"
                )
        return self

    @model_validator(mode="after")
    def _master_key_is_not_published(self) -> Settings:
        if self.master_key_bytes != QUICKSTART_MASTER_KEY:
            return self
        if self.environment != "production" and _is_local_endpoint(self.base_url):
            return self
        raise ValueError(
            "PADHOC_MASTER_KEY is the quickstart's published key, which only serves "
            f"http://localhost; {KEYGEN_HINT} (for Compose put it in deploy/.env)"
        )

    @model_validator(mode="after")
    def _bucket_secret_is_not_published(self) -> Settings:
        """Download links name the bucket's endpoint. When that is not this machine, others reach
        the bucket, and with the quickstart's secret they could read and delete every file."""
        if self.storage != "s3" or self.s3_secret_key is None:
            return self
        if self.s3_secret_key.get_secret_value() != QUICKSTART_S3_SECRET:
            return self
        endpoint = self.s3_public_endpoint or self.s3_endpoint or ""
        if _is_local_endpoint(endpoint):
            return self
        raise ValueError(
            "PADHOC_S3_SECRET_KEY is the quickstart's published secret, and download links point "
            f"at {urlsplit(endpoint).hostname or endpoint}: set a key pair of your own "
            "(PADHOC_S3_ACCESS_KEY and PADHOC_S3_SECRET_KEY; for Compose in deploy/.env, which "
            "the bucket reads too)"
        )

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
        return base64.b64decode(self.master_key.get_secret_value(), validate=True)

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
