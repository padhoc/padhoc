/** Response shapes of the Padhoc API as observed from the live server and the `*_view` functions. */

export type Role = "owner" | "admin" | "approver" | "viewer";
export type KeyType = "email" | "phone" | "id";
export type TokenKind = "agent" | "service" | "admin" | "approval";
export type SnapshotStatus = "queued" | "running" | "sealed" | "failed" | "expired";
export type DeliveryStatus =
  | "pending_approval"
  | "approved"
  | "queued"
  | "delivering"
  | "delivered"
  | "failed"
  | "rejected"
  | "expired";
export type ApprovalStatus = "pending" | "approved" | "rejected" | "expired" | "superseded";
export type DestinationType = "brevo" | "resend" | "s3" | "pull" | "feed" | "agent";
/** Platforms an agent-carried destination can name (ADR 0009); `other` gets a plain CSV. */
export const AGENT_PLATFORMS = [
  "other",
  "meta",
  "google",
  "klaviyo",
  "activecampaign",
  "linkedin",
  "tiktok",
] as const;
export type AgentPlatform = (typeof AGENT_PLATFORMS)[number];
export const AGENT_RECIPES = ["plain_csv", "sha256_csv", "meta_hashed_csv", "google_hashed_csv"] as const;
export type ChannelType = "slack" | "webhook";
export type NotificationType =
  | "approval_requested"
  | "approval_decided"
  | "delivery_delivered"
  | "delivery_failed"
  | "snapshot_failed"
  | "snapshot_expiring"
  | "deletion_request_completed"
  | "destination_proposed"
  | "segment_proposed"
  | "rule_approvals_digest";

export const NOTIFICATION_TYPES: NotificationType[] = [
  "approval_requested",
  "approval_decided",
  "delivery_delivered",
  "delivery_failed",
  "snapshot_failed",
  "snapshot_expiring",
  "deletion_request_completed",
  "destination_proposed",
  "segment_proposed",
  "rule_approvals_digest",
];

export const ROLES: Role[] = ["owner", "admin", "approver", "viewer"];
export const KEY_TYPES: KeyType[] = ["email", "phone", "id"];

export interface AuthStatus {
  needs_setup: boolean;
  email_enabled: boolean;
  version: string;
}

export interface User {
  id: string;
  email: string;
  name: string;
  has_password: boolean;
}

export interface WorkspaceSummary {
  id: string;
  slug: string;
  name: string;
  role: Role;
}

export interface Me {
  kind: "user";
  user: User;
  workspaces: WorkspaceSummary[];
}

export interface Policy {
  default_ttl_days: number;
  max_ttl_days: number;
  k_anonymity: number;
  audit_retention_days: number;
  rate_limit_previews_per_hour: number;
  rate_limit_snapshots_per_hour: number;
  rate_limit_deliveries_per_hour: number;
  rate_limit_proposals_per_hour: number;
  default_max_rows: number;
}

export type PolicyKey = keyof Policy;

export interface Workspace {
  id: string;
  slug: string;
  name: string;
  settings: Partial<Policy>;
  policy: Policy;
  role: Role;
  created_at: string;
}

export interface PublicKey {
  algorithm: string;
  public_key: string;
}

export interface Member {
  user_id: string;
  email: string;
  name: string;
  role: Role;
  since: string;
}

export interface ApiToken {
  id: string;
  kind: TokenKind;
  name: string;
  prefix: string;
  scopes: {
    source_ids?: string[];
    purposes?: string[];
    /** Destinations an agent token may deliver to; none means every one. */
    destination_ids?: string[];
    /** May redeem delivery grants and carry approved files itself (ADR 0009). */
    carry_deliveries?: boolean;
    max_delivery_rows?: number;
  } & Record<string, unknown>;
  destination_id: string | null;
  created_at: string;
  expires_at: string | null;
  last_used_at: string | null;
  revoked_at: string | null;
}

export interface CreatedToken extends ApiToken {
  token: string;
  note?: string;
}

export interface Purpose {
  id: string;
  slug: string;
  name: string;
  description: string | null;
}

export interface AuditEvent {
  id: number;
  at: string;
  actor_type: "user" | "token" | "system";
  actor_id: string | null;
  actor_label: string | null;
  action: string;
  object_type: string | null;
  object_id: string | null;
  details: unknown;
  ip: string | null;
}

export interface AuditPage {
  items: AuditEvent[];
  next_before_id: number | null;
}

export interface Notification {
  id: string;
  type: NotificationType;
  title: string;
  body: string;
  link: string | null;
  snapshot_id: string | null;
  delivery_id: string | null;
  approval_id: string | null;
  read_at: string | null;
  created_at: string;
}

export interface Inbox {
  unread: number;
  pending_approvals: number;
  items: Notification[];
}

export interface NotificationPreferences {
  preferences: Record<string, string[]>;
  email_enabled?: boolean;
}

export interface Channel {
  id: string;
  type: ChannelType;
  name: string;
  config: { url?: string; has_secret?: boolean } & Record<string, unknown>;
  types: string[] | null;
  enabled: boolean;
  created_at: string;
}

export interface CatalogColumn {
  name: string;
  type: string;
  description?: string;
  pii: boolean;
  exportable: boolean;
  nullable?: boolean;
  allowed_values?: string[] | null;
  /** Only in describe_source output: what a definition may do with the column (ADR 0013). */
  roles?: { filter: boolean | string; group_by: unknown; measures?: string[] };
}

export interface CatalogRelation {
  to: string;
  join_on: string;
  description?: string;
}

export interface CatalogDataset {
  name: string;
  description?: string;
  grain?: string;
  /** The column every person has; questions count people by it (ADR 0015). */
  person_column?: string | null;
  /** In a dataset with many rows per person: tells rows apart; a row that names no person counts as one. */
  row_column?: string | null;
  /** Only in describe_source output: the person column, or the source's key when the dataset holds it. */
  counts_people_by?: string | null;
  /** Only in describe_source output: the row column. */
  counts_rows_by?: string | null;
  purposes?: string[];
  columns: CatalogColumn[];
  relations?: CatalogRelation[];
}

export interface CatalogSegment {
  slug: string;
  name: string;
  description?: string;
  datasets?: string[];
  /** The SQL condition, as written in the catalog. */
  definition?: string;
}

export interface CatalogGlossaryEntry {
  term: string;
  definition: string;
}

export interface CatalogExampleQuery {
  name: string;
  purpose?: string;
  query: string;
  description?: string;
}

export interface Catalog {
  name?: string;
  description?: string;
  datasets: CatalogDataset[];
  segments?: CatalogSegment[];
  glossary?: CatalogGlossaryEntry[];
  example_queries?: CatalogExampleQuery[];
}

export interface CatalogVersion {
  id: string;
  template_id: string;
  version: number;
  status: "draft" | "published" | string;
  notes: string | null;
  created_at: string;
  published_at: string | null;
  datasets: string[];
}

export interface CatalogVersionDetail extends CatalogVersion {
  catalog: Catalog;
  yaml: string;
}

export interface Template {
  id: string;
  slug: string;
  name: string;
  description: string | null;
  views_schema: string;
  views_sql: string | null;
  published_version: number | null;
  created_at: string;
}

export interface TemplateDetail extends Template {
  versions: CatalogVersion[];
}

export interface ConnectionMeta {
  type?: "postgres" | "trino";
  host: string;
  port: number;
  user: string;
  /** PostgreSQL */
  dbname?: string;
  sslmode?: string;
  /** Trino */
  catalog?: string;
  http_scheme?: "http" | "https";
}

export interface ConnectionBody extends ConnectionMeta {
  password?: string;
}

export interface Source {
  id: string;
  slug: string;
  name: string;
  type: string;
  template_id: string;
  template_slug: string | null;
  connection: ConnectionMeta;
  key_column: string;
  key_type: KeyType;
  default_country: string | null;
  max_rows: number;
  statement_timeout_ms: number;
  default_ttl_days: number;
  enabled: boolean;
  /** Whether agent tokens may send SQL; structured definitions always work (ADR 0013). */
  agent_sql: boolean;
  created_at: string;
}

export interface ConnectionTestResult {
  ok: boolean;
  server_version?: string;
  user?: string;
  transaction_read_only?: boolean;
  has_padhoc_schema?: boolean;
  can_write_temp?: boolean;
  error?: string;
  [key: string]: unknown;
}

export interface SourceDescription {
  source: { id: string; slug: string; name: string; type: string; query_language: string };
  key: { column: string; type: KeyType; default_country: string | null };
  limits: { max_rows: number; default_ttl_days: number };
  catalog_version: number | null;
  catalog: Catalog | null;
  how_to_query: string;
}

export interface AutoApproveRule {
  id?: string | null;
  version?: number;
  enabled?: boolean;
  purpose: string;
  max_rows: number;
  min_rows?: number | null;
  columns?: string[] | null;
  max_change?: number | null;
  max_per_day?: number | null;
}

export interface RuleCheck {
  facts?: {
    rows: number;
    columns: string[];
    purpose: string;
    change?: {
      fraction: number | null;
      entered?: number;
      left?: number;
      reason?: string;
      approved_at?: string;
      measured_against?: { delivery_id: string; snapshot_number: number; rows: number };
    };
    rule_approvals_24h?: number;
  };
  results?: { rule_id: string; version: number; failed: { condition: string; message: string }[] }[];
  approved_by?: { rule_id: string; version: number };
}

export interface Destination {
  id: string;
  slug: string;
  name: string;
  type: DestinationType;
  accepted_key_types: KeyType[];
  requires_approval: boolean;
  auto_approve: AutoApproveRule[];
  attribute_mapping: Record<string, string>;
  enabled: boolean;
  /** An agent may propose a destination; nothing can be delivered there until an admin activates it. */
  state?: "active" | "proposed" | "declined";
  /** Who moves the file: Padhoc itself, the agent with a single-use grant, or a platform fetching a feed. */
  transport?: "padhoc" | "agent" | "feed";
  agent?: { platform: string | null; account: string | null; recipe: string | null } | null;
  proposal_note?: string | null;
  proposed_by_token_id?: string | null;
  activated_at?: string | null;
  config: Record<string, unknown>;
  has_credentials?: boolean;
  /** Only in the response that issued a feed's secret: copy it then. */
  feed_address?: string | null;
  created_at?: string;
}

export interface DestinationRef {
  id: string;
  slug: string;
  name: string;
  type: DestinationType;
}

export interface SnapshotRows {
  count: number;
  source_rows: number;
  invalid: number;
  duplicates: number;
  invalid_reasons?: Record<string, number>;
}

export interface DistributionValue {
  value: string | null;
  count: number;
}

/** `distinct` is null in perturbed reports (previews), which show only values held by at least k people. */
export type Distribution =
  | {
      values: DistributionValue[];
      distinct: number | null;
      nulls?: number;
      other: number;
      high_cardinality?: false;
    }
  | { high_cardinality: true; nulls?: number };

export interface SnapshotDiff {
  parent_id: string;
  added: number;
  removed: number;
  unchanged: number;
}

export interface SnapshotReport {
  rows: SnapshotRows;
  /** "row" for a file of rows (ADR 0016): one row per row of a dataset, not per person. */
  per?: "person" | "row";
  /** A file of rows: the people its key names, and rows that name nobody. */
  people?: { count: number | null; unnamed_rows?: number };
  /** A file of rows: columns sealed with it that never leave (the key, the row column). */
  kept_inside?: string[];
  columns: string[];
  warnings: string[];
  suppressed: boolean;
  suppressed_reason?: string;
  based_on_sample: boolean;
  distributions: Record<string, Distribution>;
  examples: Record<string, string | number | null>[];
  diff?: SnapshotDiff;
}

export interface Derivation {
  type: string;
  reason?: string;
  request_id?: string;
  requested_keys?: number;
  [key: string]: unknown;
}

export interface SnapshotSummary {
  id: string;
  number: number;
  status: SnapshotStatus;
  source_id: string;
  purpose: string;
  parent_id: string | null;
  row_count: number | null;
  fingerprint: string | null;
  created_at: string;
  sealed_at: string | null;
  expires_at: string | null;
  key_type: KeyType;
  derivation: Derivation | null;
  superseded_by_id: string | null;
}

export interface Snapshot {
  id: string;
  number: number;
  status: SnapshotStatus;
  source: { id: string; slug: string; name: string } | null;
  purpose: string;
  parent_id: string | null;
  superseded_by_id: string | null;
  key: { column: string; type: KeyType };
  /** A structured list (ADR 0013); `query` then holds the SQL Padhoc wrote from it. */
  definition: Record<string, unknown> | null;
  description: string | null;
  query: string;
  resolved_query: string | null;
  asof: string;
  catalog_version_id: string | null;
  rows: SnapshotRows | null;
  /** The columns that may leave. */
  columns: string[];
  /** "row" for a file of rows (ADR 0016). */
  per?: "person" | "row";
  rows_of?: { dataset: string; row_column: string; people: string | null };
  kept_inside?: string[];
  fingerprint: string | null;
  report: SnapshotReport | null;
  warnings: string[];
  derivation: Derivation | null;
  ttl_days: number;
  created_at: string;
  sealed_at: string | null;
  expires_at: string | null;
  data_deleted_at: string | null;
  error: string | null;
  manifest?: Record<string, unknown>;
  signature?: Record<string, unknown>;
  deliveries?: Delivery[];
  children?: SnapshotSummary[];
}

export interface Approval {
  id: string;
  delivery_id: string;
  snapshot_id: string;
  destination_id: string;
  fingerprint: string;
  status: ApprovalStatus;
  auto: boolean;
  inherited_from_id: string | null;
  decided_by_user_id: string | null;
  decided_in: "rule" | "padhoc" | "app" | null;
  /** Somebody in a connected app, as that app named them (ADR 0017). */
  decided_by: { id: string; name: string; app: string | null } | null;
  decided_at: string | null;
  comment: string | null;
  rule_check?: RuleCheck | null;
  created_at: string;
}

export interface Delivery {
  id: string;
  snapshot_id: string;
  snapshot_number: number;
  destination: DestinationRef;
  list_name: string;
  purpose: string;
  rationale: string | null;
  /** Ids of the questions the agent cited. */
  questions: string[];
  status: DeliveryStatus;
  approval: Approval | null;
  result: unknown;
  error: string | null;
  created_at: string;
  delivered_at: string | null;
}

export type QuestionCell = Record<string, string | number | boolean | null>;

/** A question an agent asked with `analyze`: protected totals, never rows (ADR 0013). */
export interface Question {
  id: string;
  number: number;
  source: { id: string; slug: string | null };
  purpose: string;
  definition: Record<string, unknown>;
  description: string;
  asof: string;
  columns: string[];
  cells: QuestionCell[];
  /** A constant note: how many groups were too small is not published. */
  withheld: string;
  withheld_values: number;
  truncated: boolean;
  warnings: string[];
  /** `dataset.column` that told people apart; absent on answers stored before ADR 0015. */
  counted_by?: string;
  protection: { min_people: number; count_noise: string; totals: string };
  created_at: string;
}

export interface ApprovalDetail {
  approval: Approval;
  delivery: Delivery;
  snapshot: Snapshot;
  parent: SnapshotSummary | null;
  destination: Destination;
  /** The file as it leaves, when the destination has a format of its own. */
  rendition: { header: string[]; rows: number | null } | null;
  questions: Question[];
}

export interface SegmentProposal {
  id: string;
  template_id: string;
  source_id: string | null;
  slug: string;
  name: string;
  description: string | null;
  definition: string;
  datasets: string[];
  note: string | null;
  status: "proposed" | "accepted" | "declined";
  decided_at: string | null;
  decision_comment: string | null;
  catalog_version_id: string | null;
  created_at: string;
}

export interface DeletionMatch {
  action: string;
  number: number;
  status: SnapshotStatus;
  delivered: boolean;
  snapshot_id: string;
}

export interface DeletionRequest {
  id: string;
  key_type: KeyType;
  masked_key: string;
  status: string;
  matches: DeletionMatch[] | null;
  error: string | null;
  created_at: string;
  completed_at: string | null;
}

export interface ListResponse<T> {
  items: T[];
}

export interface WorkspaceUser {
  id: string;
  email: string;
  name: string;
  role: Role;
}
