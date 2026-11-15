/**
 * HTTP client for the Padhoc REST API.
 *
 * Two audiences use it:
 *
 * - **Consumers** with a service token call `fetchSnapshot`, which requests a grant, downloads
 *   every file, verifies hashes and signature and only then returns.
 * - **Agents** (or scripts acting as one) with an agent token call the thin wrappers around the
 *   agent endpoints: `describeSource`, `previewQuery`, `createSnapshot`, ...
 *
 * Everything but `fetchSnapshot` works in browsers too; `fetchSnapshot` writes files and needs Node.
 */

import { sha256 } from "@noble/hashes/sha2.js";
import { hexEncode } from "./encoding.js";
import { ApiError, PadhocError, VerificationError } from "./errors.js";
import type { Manifest } from "./manifest.js";
import { nodeRuntime } from "./node-runtime.js";
import { type SignatureDocument, verifySignature } from "./signing.js";
import { safeJoin } from "./verify.js";

export const DEFAULT_TIMEOUT_MS = 60_000;
export const USER_AGENT = "padhoc-typescript-sdk/0.1";

export type JsonObject = Record<string, unknown>;
export type QueryParams = Record<string, string | number | boolean | null | undefined>;

export interface ClientOptions {
  /** Skip the `GET /me` lookup by passing the workspace id up front. */
  workspaceId?: string;
  /** Per-request timeout for API calls (not for file downloads, which use an idle timeout). */
  timeoutMs?: number;
  /** Custom `fetch` implementation, e.g. for tests. Defaults to `globalThis.fetch`. */
  fetch?: typeof fetch;
}

export interface CreateSnapshotOptions {
  /** A structured list (ADR 0013); pass `null` as the query when you use it. */
  definition?: JsonObject;
  ttlDays?: number;
  parentId?: string;
  /** Sent as the `Idempotency-Key` header. */
  idempotencyKey?: string;
}

export interface DeliverSnapshotOptions {
  /** Why the agent wants this list; the approver reads it. */
  rationale?: string;
  /** Ids or numbers of the `analyze` questions behind the list. */
  questions?: string[];
  /** Sent as the `Idempotency-Key` header. */
  idempotencyKey?: string;
}

export interface AnalyzeOptions {
  by?: string[];
  where?: JsonObject[];
  dataset?: string;
}

export interface GrantFile {
  path: string;
  url: string;
}

export interface Grant {
  grant_id: string;
  fingerprint: string;
  expires_at: string;
  manifest: Manifest;
  signature: SignatureDocument;
  public_key: string;
  files: GrantFile[];
  [key: string]: unknown;
}

export interface FetchSnapshotOptions {
  /** Base64 Ed25519 public key of the workspace to pin. */
  publicKey?: string | null;
}

export interface FetchedSnapshot {
  snapshotId: string;
  fingerprint: string;
  /** Absolute path of the directory the snapshot was written to. */
  directory: string;
  manifest: Manifest;
}

interface RequestOptions {
  json?: unknown;
  query?: QueryParams;
  headers?: Record<string, string>;
}

function encodeQuery(params: QueryParams | undefined): string {
  if (!params) return "";
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null) continue;
    search.set(key, String(value));
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

function segment(value: string): string {
  return encodeURIComponent(value);
}

/** Client for one Padhoc base URL and token. Use one instance per token. */
export class Client {
  readonly baseUrl: string;
  readonly timeoutMs: number;
  private readonly token: string;
  private readonly fetchImpl: typeof fetch | undefined;
  private workspaceIdPromise: Promise<string> | undefined;

  constructor(baseUrl: string, token: string, options: ClientOptions = {}) {
    this.baseUrl = baseUrl.replace(/\/+$/, "");
    this.token = token;
    this.timeoutMs = options.timeoutMs ?? DEFAULT_TIMEOUT_MS;
    this.fetchImpl = options.fetch;
    if (options.workspaceId !== undefined) {
      this.workspaceIdPromise = Promise.resolve(options.workspaceId);
    }
  }

  // -- plumbing ---------------------------------------------------------------------------

  private get fetchFn(): typeof fetch {
    const impl = this.fetchImpl ?? globalThis.fetch;
    if (typeof impl !== "function") {
      throw new PadhocError("fetch is not available; pass one via the `fetch` option");
    }
    return impl;
  }

  private async request<T = unknown>(method: string, path: string, options: RequestOptions = {}): Promise<T> {
    const url = `${this.baseUrl}/api/v1${path}${encodeQuery(options.query)}`;
    const headers: Record<string, string> = {
      Authorization: `Bearer ${this.token}`,
      "User-Agent": USER_AGENT,
      Accept: "application/json",
      ...options.headers,
    };
    const init: RequestInit = { method, headers, signal: AbortSignal.timeout(this.timeoutMs) };
    if (options.json !== undefined) {
      headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(options.json);
    }
    const response = await this.fetchFn(url, init);
    if (response.status >= 400) {
      throw await apiErrorFrom(response);
    }
    if (response.status === 204) {
      return null as T;
    }
    const text = await response.text();
    return (text ? JSON.parse(text) : null) as T;
  }

  /** The workspace id, resolved lazily from `GET /api/v1/me` for tokens. */
  workspaceId(): Promise<string> {
    this.workspaceIdPromise ??= this.request<{ workspace?: { id?: unknown } }>("GET", "/me")
      .then((me) => {
        const id = me?.workspace?.id;
        if (id === undefined || id === null) {
          throw new PadhocError("GET /me did not return a workspace id; pass workspaceId explicitly");
        }
        return String(id);
      })
      .catch((error: unknown) => {
        this.workspaceIdPromise = undefined;
        throw error;
      });
    return this.workspaceIdPromise;
  }

  private async ws(path: string): Promise<string> {
    return `/workspaces/${segment(await this.workspaceId())}${path}`;
  }

  private async items(path: string, query?: QueryParams): Promise<JsonObject[]> {
    const body = await this.request<{ items?: JsonObject[] }>("GET", await this.ws(path), { query });
    return Array.isArray(body?.items) ? body.items : [];
  }

  // -- agent endpoints --------------------------------------------------------------------

  listSources(): Promise<JsonObject[]> {
    return this.items("/sources");
  }

  async describeSource(sourceId: string): Promise<JsonObject> {
    return this.request<JsonObject>("GET", await this.ws(`/sources/${segment(sourceId)}/describe`));
  }

  async getDataset(sourceId: string, dataset: string): Promise<JsonObject> {
    return this.request<JsonObject>(
      "GET",
      await this.ws(`/sources/${segment(sourceId)}/datasets/${segment(dataset)}`),
    );
  }

  /** Ask a question: protected totals per group, never rows (ADR 0013). */
  async analyze(
    sourceId: string,
    purpose: string,
    measures: string[],
    options: AnalyzeOptions = {},
  ): Promise<JsonObject> {
    const body: JsonObject = { source_id: sourceId, purpose, measures };
    if (options.by?.length) body.by = options.by;
    if (options.where?.length) body.where = options.where;
    if (options.dataset) body.dataset = options.dataset;
    return this.request<JsonObject>("POST", await this.ws("/questions"), { json: body });
  }

  /** Try a list given as a structured definition. */
  async previewDefinition(sourceId: string, definition: JsonObject, purpose: string): Promise<JsonObject> {
    return this.request<JsonObject>("POST", await this.ws("/preview"), {
      json: { source_id: sourceId, definition, purpose },
    });
  }

  /** Try a list given as SQL, on sources that accept agent SQL. */
  async previewQuery(sourceId: string, query: string, purpose: string): Promise<JsonObject> {
    return this.request<JsonObject>("POST", await this.ws("/preview"), {
      json: { source_id: sourceId, query, purpose },
    });
  }

  async createSnapshot(
    sourceId: string,
    query: string | null,
    purpose: string,
    options: CreateSnapshotOptions = {},
  ): Promise<JsonObject> {
    const body: JsonObject = { source_id: sourceId, purpose };
    if (query !== null) body.query = query;
    if (options.definition !== undefined) body.definition = options.definition;
    if (options.ttlDays !== undefined) body.ttl_days = options.ttlDays;
    if (options.parentId !== undefined) body.parent_id = options.parentId;
    return this.request<JsonObject>("POST", await this.ws("/snapshots"), {
      json: body,
      headers: idempotencyHeaders(options.idempotencyKey),
    });
  }

  async getSnapshot(snapshotId: string): Promise<JsonObject> {
    return this.request<JsonObject>("GET", await this.ws(`/snapshots/${segment(snapshotId)}`));
  }

  listSnapshots(params: QueryParams = {}): Promise<JsonObject[]> {
    return this.items("/snapshots", params);
  }

  listDestinations(): Promise<JsonObject[]> {
    return this.items("/destinations");
  }

  async deliverSnapshot(
    snapshotId: string,
    destination: string,
    listName: string,
    options: DeliverSnapshotOptions = {},
  ): Promise<JsonObject> {
    const body: JsonObject = { snapshot_id: snapshotId, destination, list_name: listName };
    if (options.rationale) body.rationale = options.rationale;
    if (options.questions?.length) body.questions = options.questions;
    return this.request<JsonObject>("POST", await this.ws("/deliveries"), {
      json: body,
      headers: idempotencyHeaders(options.idempotencyKey),
    });
  }

  async getDelivery(deliveryId: string): Promise<JsonObject> {
    return this.request<JsonObject>("GET", await this.ws(`/deliveries/${segment(deliveryId)}`));
  }

  // -- consumer endpoints -----------------------------------------------------------------

  /** Ask for short-lived download URLs. Needs a service token with an approved delivery. */
  async requestGrant(snapshotId: string): Promise<Grant> {
    return this.request<Grant>("POST", await this.ws(`/snapshots/${segment(snapshotId)}/grants`), {
      json: {},
    });
  }

  /**
   * Download and verify a snapshot into `destDir` (Node only). Rejects with `VerificationError`
   * before returning anything on mismatch.
   */
  fetchSnapshot(
    snapshotId: string,
    destDir: string,
    options: FetchSnapshotOptions = {},
  ): Promise<FetchedSnapshot> {
    return fetchSnapshot(this, snapshotId, destDir, options);
  }

  /**
   * Download one URL to `target` while hashing it. Returns the hex digest and the byte count.
   * No authorization header is sent: download URLs are presigned. The timeout is an idle timeout
   * between chunks, so large files are not cut off.
   */
  async download(url: string, target: string): Promise<{ sha256: string; size: number }> {
    const { fs } = await nodeRuntime();
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;
    const arm = () => {
      if (timer !== undefined) clearTimeout(timer);
      timer = setTimeout(
        () =>
          controller.abort(new PadhocError(`download timed out after ${this.timeoutMs} ms of inactivity`)),
        this.timeoutMs,
      );
    };
    arm();
    try {
      const response = await this.fetchFn(url, { signal: controller.signal });
      if (!response.ok) {
        throw new ApiError(
          response.status,
          "download_failed",
          `download failed with HTTP ${response.status}`,
        );
      }
      const hasher = sha256.create();
      let size = 0;
      const handle = await fs.open(target, "w");
      try {
        if (response.body) {
          const reader = response.body.getReader();
          for (;;) {
            const { done, value } = await reader.read();
            if (done) break;
            arm();
            hasher.update(value);
            size += value.byteLength;
            await handle.write(value);
          }
        }
      } finally {
        await handle.close();
      }
      return { sha256: hexEncode(hasher.digest()), size };
    } finally {
      if (timer !== undefined) clearTimeout(timer);
    }
  }
}

function idempotencyHeaders(key: string | undefined): Record<string, string> {
  return key ? { "Idempotency-Key": key } : {};
}

async function apiErrorFrom(response: Response): Promise<ApiError> {
  const text = await response.text();
  let payload: unknown;
  try {
    payload = JSON.parse(text);
  } catch {
    payload = undefined;
  }
  let error: Record<string, unknown> = { code: "http_error", message: text };
  if (typeof payload === "object" && payload !== null) {
    const body = payload as Record<string, unknown>;
    const envelope = body.error;
    error = typeof envelope === "object" && envelope !== null ? (envelope as Record<string, unknown>) : body;
  }
  return new ApiError(
    response.status,
    String(error.code ?? "http_error"),
    String(error.message ?? text),
    error.details,
  );
}

/**
 * Request a grant for `snapshotId`, verify its signature, download every file in
 * `manifest.files` plus the membership index into `destDir` while hashing, and delete the
 * offending file and reject on any mismatch. Node only.
 */
export async function fetchSnapshot(
  client: Client,
  snapshotId: string,
  destDir: string,
  options: FetchSnapshotOptions = {},
): Promise<FetchedSnapshot> {
  const { fs, path } = await nodeRuntime();
  const grant = await client.requestGrant(snapshotId);
  const manifest = grant.manifest;
  const signatureDoc = grant.signature;
  const fp = verifySignature(manifest, signatureDoc, { publicKey: options.publicKey });
  if (typeof manifest !== "object" || manifest === null || !Array.isArray(manifest.files)) {
    throw new VerificationError("grant manifest has no files list");
  }

  const root = path.resolve(destDir);
  await fs.mkdir(root, { recursive: true });
  await fs.writeFile(path.join(root, "manifest.json"), JSON.stringify(manifest, null, 2));
  await fs.writeFile(path.join(root, "signature.json"), JSON.stringify(signatureDoc, null, 2));

  const urls = new Map<string, string>();
  for (const file of Array.isArray(grant.files) ? grant.files : []) {
    urls.set(String(file.path), String(file.url));
  }
  const expected = new Map<string, { sha256: string; size?: number }>();
  for (const entry of manifest.files) {
    expected.set(String(entry.path), entry);
  }
  const index = manifest.membership_index;
  if (typeof index !== "object" || index === null) {
    throw new VerificationError("grant manifest has no membership index");
  }
  expected.set(String(index.path), index);

  for (const [relPath, entry] of expected) {
    const url = urls.get(relPath);
    if (url === undefined) {
      throw new VerificationError(`grant did not include a URL for ${relPath}`);
    }
    const target = await safeJoin(root, relPath);
    await fs.mkdir(path.dirname(target), { recursive: true });
    const { sha256: digest, size } = await client.download(url, target);
    if (digest !== entry.sha256) {
      await fs.rm(target, { force: true });
      throw new VerificationError(`hash mismatch for ${relPath}`);
    }
    if (Object.hasOwn(entry, "size") && size !== Number(entry.size)) {
      await fs.rm(target, { force: true });
      throw new VerificationError(`size mismatch for ${relPath}`);
    }
  }

  return { snapshotId: String(manifest.snapshot_id), fingerprint: fp, directory: root, manifest };
}
