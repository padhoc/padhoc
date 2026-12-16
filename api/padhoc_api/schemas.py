"""Request bodies. Responses are plain dicts built by the services (one shape for REST and MCP)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from padhoc_core.definitions import ListDefinition, QuestionDefinition
from padhoc_core.services import living_lists, queries, segment_proposals


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --- auth ---------------------------------------------------------------------------------------


class SetupRequest(Strict):
    token: str
    email: str
    name: str = ""
    password: str
    workspace_name: str = "My workspace"


class LoginRequest(Strict):
    email: str
    password: str


class MagicLinkRequest(Strict):
    email: str
    return_to: str | None = Field(
        default=None, max_length=200, description="The console page to open after signing in"
    )


class MagicLinkConsume(Strict):
    token: str


class ChangePasswordRequest(Strict):
    current_password: str
    new_password: str


# --- workspace ----------------------------------------------------------------------------------


class WorkspaceCreate(Strict):
    name: str = Field(min_length=1, max_length=200)
    slug: str | None = None


class WorkspaceUpdate(Strict):
    name: str | None = None
    settings: dict[str, int | None] | None = None


class MemberAdd(Strict):
    email: str
    name: str = ""
    role: Literal["owner", "admin", "approver", "viewer"] = "viewer"
    password: str | None = Field(
        default=None, description="Set an initial password; otherwise the user needs a magic link"
    )


class MemberRole(Strict):
    role: Literal["owner", "admin", "approver", "viewer"]


class TokenCreate(Strict):
    kind: Literal["agent", "service", "admin", "approval"]
    name: str = Field(min_length=1, max_length=200)
    source_ids: list[str] | None = None
    purposes: list[str] | None = None
    destination_id: str | None = None
    expires_at: datetime | None = None
    destination_ids: list[str] | None = Field(
        default=None,
        description="Destinations an agent token may deliver to, or an approval key decide on; "
        "empty means all",
    )
    carry_deliveries: bool = Field(
        default=False, description="May redeem delivery grants and carry approved files itself"
    )
    max_delivery_rows: int | None = Field(default=None, ge=1)


class PurposeCreate(Strict):
    slug: str
    name: str
    description: str | None = None


# --- sources ------------------------------------------------------------------------------------


class TemplateCreate(Strict):
    name: str
    slug: str | None = None
    description: str | None = None
    views_schema: str = "padhoc"
    views_sql: str | None = None


class TemplateUpdate(Strict):
    name: str | None = None
    description: str | None = None
    views_sql: str | None = None


class CatalogDraftCreate(Strict):
    catalog: dict[str, Any] | None = None
    yaml: str | None = None
    notes: str | None = None
    from_source_id: str | None = Field(
        default=None, description="Introspect this source instead of supplying a catalog"
    )


class CatalogDraftUpdate(Strict):
    catalog: dict[str, Any] | None = None
    yaml: str | None = None
    notes: str | None = None


class ConnectionBody(Strict):
    type: Literal["postgres", "trino"] = "postgres"
    host: str
    port: int = 5432
    dbname: str | None = Field(default=None, description="PostgreSQL only")
    user: str
    password: str = ""
    sslmode: str | None = Field(default=None, description="PostgreSQL only")
    options: dict[str, str] | None = Field(default=None, description="PostgreSQL only")
    catalog: str | None = Field(
        default=None, description="Trino only: the catalog that holds the views"
    )
    http_scheme: Literal["http", "https"] | None = Field(default=None, description="Trino only")
    verify_tls: bool | None = Field(default=None, description="Trino only")


class SourceCreate(Strict):
    template_id: str
    name: str
    slug: str | None = None
    connection: ConnectionBody
    key_column: str
    key_type: Literal["email", "phone", "id"]
    default_country: str | None = None
    max_rows: int | None = None
    statement_timeout_ms: int | None = None
    default_ttl_days: int | None = None
    agent_sql: bool = Field(
        default=False, description="Let agent tokens send SQL; structured definitions always work"
    )


class SourceUpdate(Strict):
    name: str | None = None
    connection: ConnectionBody | None = None
    key_column: str | None = None
    key_type: Literal["email", "phone", "id"] | None = None
    default_country: str | None = None
    max_rows: int | None = None
    statement_timeout_ms: int | None = None
    default_ttl_days: int | None = None
    enabled: bool | None = None
    agent_sql: bool | None = None


class ConnectionTest(Strict):
    connection: ConnectionBody
    statement_timeout_ms: int = 10_000


# --- agent --------------------------------------------------------------------------------------


class PreviewRequest(Strict):
    source_id: str = Field(description="Source id or slug")
    purpose: str
    definition: ListDefinition | None = None
    query: str | None = Field(
        default=None,
        max_length=queries.MAX_QUERY_CHARS,
        description="SQL, where the source allows it",
    )


class SnapshotCreate(Strict):
    source_id: str
    purpose: str
    definition: ListDefinition | None = None
    query: str | None = Field(
        default=None,
        max_length=queries.MAX_QUERY_CHARS,
        description="SQL, where the source allows it",
    )
    ttl_days: int | None = None
    parent_id: str | None = None


class QuestionCreate(QuestionDefinition):
    source_id: str = Field(description="Source id or slug")
    purpose: str

    def definition(self) -> QuestionDefinition:
        return QuestionDefinition.model_validate(
            self.model_dump(by_alias=True, exclude={"source_id", "purpose"})
        )


class SegmentProposalCreate(Strict):
    source_id: str = Field(description="Source id or slug")
    slug: str = Field(min_length=1, max_length=63)
    name: str = Field(min_length=1, max_length=200)
    definition: str = Field(
        min_length=1, max_length=segment_proposals.MAX_DEFINITION, description="A SQL condition"
    )
    datasets: list[str] = Field(min_length=1, max_length=segment_proposals.MAX_DATASETS)
    description: str | None = Field(default=None, max_length=segment_proposals.MAX_DESCRIPTION)
    note: str | None = Field(default=None, max_length=segment_proposals.MAX_NOTE)


class ProposalDecision(Strict):
    comment: str | None = Field(default=None, max_length=1000)


class DeliveryCreate(Strict):
    snapshot_id: str
    destination: str = Field(description="Destination id or slug")
    list_name: str
    rationale: str | None = Field(default=None, max_length=4000)
    questions: list[str] | None = Field(
        default=None, max_length=10, description="Ids or numbers of the questions behind it"
    )


class DecidedByBody(Strict):
    id: str = Field(min_length=1, max_length=200, description="The person's id in your app")
    name: str = Field(min_length=1, max_length=200, description="Their name, as people know them")


class DecisionBody(Strict):
    comment: str | None = Field(default=None, max_length=4000)
    fingerprint: str | None = Field(
        default=None,
        max_length=80,
        description="The fingerprint of the file that was shown. Required for an approval key",
    )
    decided_by: DecidedByBody | None = Field(
        default=None, description="Who decided, in your app. Required for an approval key"
    )


class DestinationProposal(Strict):
    name: str = Field(min_length=1, max_length=200)
    platform: Literal["meta", "google", "klaviyo", "activecampaign", "linkedin", "tiktok", "other"]
    account: str = Field(min_length=1, max_length=200)
    accepted_key_types: list[Literal["email", "phone", "id"]] | None = None
    attribute_mapping: dict[str, str] | None = None
    recipe: Literal["plain_csv", "meta_hashed_csv", "google_hashed_csv", "sha256_csv"] | None = None
    note: str | None = Field(default=None, max_length=1000)


class GrantRedeem(Strict):
    grant: str = Field(min_length=10, max_length=200)


class DeliveryConfirm(Strict):
    outcome: Literal["delivered", "failed"]
    platform_ref: str | None = Field(default=None, max_length=200)
    counts: dict[str, int] | None = None
    note: str | None = Field(default=None, max_length=500)


# --- admin --------------------------------------------------------------------------------------


class DestinationCreate(Strict):
    name: str
    slug: str | None = None
    type: Literal["brevo", "resend", "s3", "pull", "agent", "feed"]
    config: dict[str, Any] = Field(default_factory=dict)
    credentials: dict[str, Any] | None = None
    accepted_key_types: list[Literal["email", "phone", "id"]] | None = None
    attribute_mapping: dict[str, str] | None = None
    auto_approve: list[dict[str, Any]] | None = None


class ListSave(Strict):
    source_id: str
    purpose: str
    definition: ListDefinition | None = None
    query: str | None = Field(default=None, min_length=1, max_length=queries.MAX_QUERY_CHARS)
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=living_lists.MAX_DESCRIPTION)
    destination: str | None = None
    ttl_days: int | None = Field(default=None, ge=1)


class DestinationUpdate(Strict):
    name: str | None = None
    config: dict[str, Any] | None = None
    credentials: dict[str, Any] | None = None
    accepted_key_types: list[Literal["email", "phone", "id"]] | None = None
    attribute_mapping: dict[str, str] | None = None
    auto_approve: list[dict[str, Any]] | None = None
    enabled: bool | None = None


class ChannelCreate(Strict):
    type: Literal["slack", "webhook"]
    name: str = ""
    url: str
    secret: str | None = None
    types: list[str] | None = None


class PreferencesUpdate(Strict):
    preferences: dict[str, list[str]]


class MarkReadBody(Strict):
    ids: list[str] | None = None


class DeletionRequestCreate(Strict):
    key: str
    key_type: Literal["email", "phone", "id"]
    default_country: str | None = None
