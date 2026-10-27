import { readFileSync } from "node:fs";
import { access, readFile } from "node:fs/promises";
import path from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  ApiError,
  Client,
  type Grant,
  type Manifest,
  mcpServerConfig,
  type SignatureDocument,
  VerificationError,
  verifySnapshotDir,
} from "../src/index.js";
import { fixturePath, makeTempDir, readFixture, readJsonFixture, removeDir } from "./fixtures.js";

const BASE = "https://sealpod.test";
const WS = "00000000-0000-4000-8000-0000000000aa";
const SNAPSHOT = "00000000-0000-4000-8000-000000000001";
const manifest = readJsonFixture<Manifest>("manifest.json");
const signature = readJsonFixture<SignatureDocument>("signature.json");
const publicKey = readFileSync(fixturePath("public_key.txt"), "utf8").trim();
const parquet = readFixture("data/part-00000.parquet");
const membership = readFixture("membership.bin");

interface Recorded {
  method: string;
  url: string;
  headers: Headers;
  body: string | null;
}

type Handler = (request: Recorded) => Response | Promise<Response>;

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
}

function bytes(data: Uint8Array, status = 200): Response {
  return new Response(data, { status, headers: { "content-type": "application/octet-stream" } });
}

/** A tiny fake server: routes keyed by "METHOD url" and a log of what was called. */
function fakeFetch(routes: Record<string, Handler>) {
  const calls: Recorded[] = [];
  const fetchImpl = vi.fn(async (input: string | URL | Request, init?: RequestInit): Promise<Response> => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
    const method = (init?.method ?? "GET").toUpperCase();
    const body = typeof init?.body === "string" ? init.body : null;
    const recorded: Recorded = { method, url, headers: new Headers(init?.headers), body };
    calls.push(recorded);
    const handler = routes[`${method} ${url.split("?")[0]}`];
    if (!handler)
      return json({ error: { code: "not_found", message: `no route for ${method} ${url}` } }, 404);
    return handler(recorded);
  });
  return { fetchImpl: fetchImpl as unknown as typeof fetch, calls };
}

function grantFor(overrides: Partial<Grant> = {}): Grant {
  return {
    grant_id: "grant-1",
    fingerprint: signature.fingerprint,
    expires_at: "2026-10-27T11:00:00+00:00",
    manifest,
    signature,
    public_key: signature.public_key,
    files: [
      { path: "data/part-00000.parquet", url: "https://files.test/part" },
      { path: "membership.bin", url: "https://files.test/membership" },
    ],
    ...overrides,
  };
}

function snapshotRoutes(grant: Grant, part: Uint8Array = parquet): Record<string, Handler> {
  return {
    [`GET ${BASE}/api/v1/me`]: () => json({ kind: "token", workspace: { id: WS } }),
    [`POST ${BASE}/api/v1/workspaces/${WS}/snapshots/${SNAPSHOT}/grants`]: () => json(grant),
    "GET https://files.test/part": () => bytes(part),
    "GET https://files.test/membership": () => bytes(membership),
  };
}

describe("Client.fetchSnapshot", () => {
  let dir: string | undefined;

  afterEach(async () => {
    await removeDir(dir);
    dir = undefined;
    vi.unstubAllGlobals();
  });

  it("requests a grant, downloads every file, verifies and returns", async () => {
    dir = await makeTempDir();
    const { fetchImpl, calls } = fakeFetch(snapshotRoutes(grantFor()));
    const client = new Client(`${BASE}/`, "sp_service_x", { fetch: fetchImpl });

    const out = path.join(dir, "snapshot");
    const fetched = await client.fetchSnapshot(SNAPSHOT, out, { publicKey });
    expect(fetched).toMatchObject({
      snapshotId: SNAPSHOT,
      fingerprint: signature.fingerprint,
      directory: out,
    });
    expect(fetched.manifest.rows.count).toBe(4);

    expect(new Uint8Array(await readFile(path.join(out, "data", "part-00000.parquet")))).toEqual(parquet);
    expect(new Uint8Array(await readFile(path.join(out, "membership.bin")))).toEqual(membership);
    expect(JSON.parse(await readFile(path.join(out, "manifest.json"), "utf8"))).toEqual(manifest);
    expect(JSON.parse(await readFile(path.join(out, "signature.json"), "utf8"))).toEqual(signature);

    const verified = await verifySnapshotDir(out, { publicKey });
    expect(verified.ok).toBe(true);
    expect(verified.filesChecked).toEqual(["data/part-00000.parquet"]);

    expect(calls.map((call) => `${call.method} ${call.url}`)).toEqual([
      `GET ${BASE}/api/v1/me`,
      `POST ${BASE}/api/v1/workspaces/${WS}/snapshots/${SNAPSHOT}/grants`,
      "GET https://files.test/part",
      "GET https://files.test/membership",
    ]);
    const grantCall = calls[1];
    expect(grantCall?.headers.get("authorization")).toBe("Bearer sp_service_x");
    expect(grantCall?.headers.get("content-type")).toBe("application/json");
    expect(grantCall?.body).toBe("{}");
    // Presigned download URLs must not receive the API token.
    expect(calls[2]?.headers.get("authorization")).toBeNull();

    // The workspace id is cached: a second call does not hit /me again.
    await client.requestGrant(SNAPSHOT);
    expect(calls.filter((call) => call.url.endsWith("/me"))).toHaveLength(1);
  });

  it("rejects and removes the file on a hash mismatch", async () => {
    dir = await makeTempDir();
    const corrupted = new Uint8Array(parquet);
    corrupted[200] = (corrupted[200] ?? 0) ^ 0x55;
    const { fetchImpl } = fakeFetch(snapshotRoutes(grantFor(), corrupted));
    const client = new Client(BASE, "t", { fetch: fetchImpl, workspaceId: WS });

    await expect(client.fetchSnapshot(SNAPSHOT, dir)).rejects.toThrow(VerificationError);
    await expect(client.fetchSnapshot(SNAPSHOT, dir)).rejects.toThrow(
      /hash mismatch for data\/part-00000.parquet/,
    );
    await expect(access(path.join(dir, "data", "part-00000.parquet"))).rejects.toThrow();
  });

  it("rejects a tampered manifest before downloading anything", async () => {
    dir = await makeTempDir();
    const tampered = readJsonFixture<Manifest>("manifest.tampered.json");
    const { fetchImpl, calls } = fakeFetch(snapshotRoutes(grantFor({ manifest: tampered })));
    const client = new Client(BASE, "t", { fetch: fetchImpl, workspaceId: WS });

    await expect(client.fetchSnapshot(SNAPSHOT, dir)).rejects.toThrow(/fingerprint mismatch/);
    expect(calls.some((call) => call.url.startsWith("https://files.test/"))).toBe(false);
    await expect(access(path.join(dir, "manifest.json"))).rejects.toThrow();
  });

  it("rejects a grant signed by a key other than the pinned one", async () => {
    dir = await makeTempDir();
    const { fetchImpl } = fakeFetch(snapshotRoutes(grantFor()));
    const client = new Client(BASE, "t", { fetch: fetchImpl, workspaceId: WS });
    await expect(
      client.fetchSnapshot(SNAPSHOT, dir, { publicKey: `B${publicKey.slice(1)}` }),
    ).rejects.toThrow(/pinned/);
  });

  it("rejects a grant that lacks a download URL", async () => {
    dir = await makeTempDir();
    const grant = grantFor({ files: [{ path: "data/part-00000.parquet", url: "https://files.test/part" }] });
    const { fetchImpl } = fakeFetch(snapshotRoutes(grant));
    const client = new Client(BASE, "t", { fetch: fetchImpl, workspaceId: WS });
    await expect(client.fetchSnapshot(SNAPSHOT, dir)).rejects.toThrow(
      /grant did not include a URL for membership.bin/,
    );
  });

  it("rejects when a download fails", async () => {
    dir = await makeTempDir();
    const routes = snapshotRoutes(grantFor());
    routes["GET https://files.test/part"] = () => new Response("gone", { status: 403 });
    const { fetchImpl } = fakeFetch(routes);
    const client = new Client(BASE, "t", { fetch: fetchImpl, workspaceId: WS });
    const failure = await client.fetchSnapshot(SNAPSHOT, dir).catch((error: unknown) => error);
    expect(failure).toBeInstanceOf(ApiError);
    expect((failure as ApiError).status).toBe(403);
    expect((failure as ApiError).code).toBe("download_failed");
  });

  it("refuses manifests whose paths escape the destination directory", async () => {
    dir = await makeTempDir();
    const { signManifest } = await import("../src/index.js");
    const { FIXTURE_SEED } = await import("./fixtures.js");
    const escaping = structuredClone(manifest);
    const first = escaping.files[0];
    if (first) first.path = "../escape.parquet";
    const grant = grantFor({
      manifest: escaping,
      signature: signManifest(escaping, FIXTURE_SEED),
      files: [
        { path: "../escape.parquet", url: "https://files.test/part" },
        { path: "membership.bin", url: "https://files.test/membership" },
      ],
    });
    const { fetchImpl } = fakeFetch(snapshotRoutes(grant));
    const client = new Client(BASE, "t", { fetch: fetchImpl, workspaceId: WS });
    await expect(client.fetchSnapshot(SNAPSHOT, path.join(dir, "snap"))).rejects.toThrow(
      /outside the snapshot/,
    );
    await expect(access(path.join(dir, "escape.parquet"))).rejects.toThrow();
  });

  it("uses globalThis.fetch when no fetch option is given", async () => {
    const { fetchImpl, calls } = fakeFetch({
      [`GET ${BASE}/api/v1/workspaces/${WS}/sources`]: () => json({ items: [{ id: "src-1" }] }),
    });
    vi.stubGlobal("fetch", fetchImpl);
    const client = new Client(BASE, "t", { workspaceId: WS });
    expect(await client.listSources()).toEqual([{ id: "src-1" }]);
    expect(calls).toHaveLength(1);
  });
});

describe("Client API calls", () => {
  it("maps API error envelopes to ApiError", async () => {
    const { fetchImpl } = fakeFetch({
      [`GET ${BASE}/api/v1/workspaces/${WS}/snapshots/nope`]: () =>
        json(
          { error: { code: "not_approved", message: "no approved delivery", details: { snapshot: "nope" } } },
          403,
        ),
      [`GET ${BASE}/api/v1/workspaces/${WS}/deliveries/html`]: () =>
        new Response("<h1>Bad Gateway</h1>", { status: 502, headers: { "content-type": "text/html" } }),
      [`GET ${BASE}/api/v1/workspaces/${WS}/deliveries/flat`]: () =>
        json({ code: "flat", message: "no envelope" }, 400),
    });
    const client = new Client(BASE, "t", { fetch: fetchImpl, workspaceId: WS });

    const error = await client.getSnapshot("nope").catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({
      name: "ApiError",
      status: 403,
      code: "not_approved",
      message: "no approved delivery",
      details: { snapshot: "nope" },
    });
    expect(String(error)).toBe("ApiError: 403 not_approved: no approved delivery");

    const html = await client.getDelivery("html").catch((e: unknown) => e);
    expect(html).toMatchObject({ status: 502, code: "http_error", message: "<h1>Bad Gateway</h1>" });

    const flat = await client.getDelivery("flat").catch((e: unknown) => e);
    expect(flat).toMatchObject({ status: 400, code: "flat", message: "no envelope" });
  });

  it("sends JSON bodies, idempotency keys and query parameters", async () => {
    const { fetchImpl, calls } = fakeFetch({
      [`POST ${BASE}/api/v1/workspaces/${WS}/snapshots`]: () =>
        json({ id: "snap-1", status: "sealing" }, 201),
      [`GET ${BASE}/api/v1/workspaces/${WS}/snapshots`]: () => json({ items: [{ id: "snap-1" }] }),
      [`POST ${BASE}/api/v1/workspaces/${WS}/deliveries`]: () => json({ id: "del-1" }),
      [`POST ${BASE}/api/v1/workspaces/${WS}/preview`]: () => json({ rows: [] }),
      [`GET ${BASE}/api/v1/workspaces/${WS}/sources/src%201/describe`]: () => json({ datasets: [] }),
      [`GET ${BASE}/api/v1/workspaces/${WS}/sources/src/datasets/contacts`]: () => json({ columns: [] }),
      [`GET ${BASE}/api/v1/workspaces/${WS}/destinations`]: () => json({ items: [] }),
    });
    const client = new Client(BASE, "t", { fetch: fetchImpl, workspaceId: WS });

    const created = await client.createSnapshot("src", "SELECT 1", "marketing", {
      ttlDays: 7,
      parentId: "parent",
      idempotencyKey: "idem-1",
    });
    expect(created).toEqual({ id: "snap-1", status: "sealing" });
    expect(calls[0]?.headers.get("idempotency-key")).toBe("idem-1");
    expect(JSON.parse(calls[0]?.body ?? "")).toEqual({
      source_id: "src",
      query: "SELECT 1",
      purpose: "marketing",
      ttl_days: 7,
      parent_id: "parent",
    });

    await client.createSnapshot("src", "SELECT 1", "marketing");
    expect(calls[1]?.headers.has("idempotency-key")).toBe(false);
    expect(JSON.parse(calls[1]?.body ?? "")).toEqual({
      source_id: "src",
      query: "SELECT 1",
      purpose: "marketing",
    });

    expect(
      await client.listSnapshots({ status: "sealed", limit: 10, cursor: undefined, parent: null }),
    ).toEqual([{ id: "snap-1" }]);
    expect(calls[2]?.url).toBe(`${BASE}/api/v1/workspaces/${WS}/snapshots?status=sealed&limit=10`);

    await client.deliverSnapshot("snap-1", "rondo", "fans", { idempotencyKey: "idem-2" });
    expect(calls[3]?.headers.get("idempotency-key")).toBe("idem-2");
    expect(JSON.parse(calls[3]?.body ?? "")).toEqual({
      snapshot_id: "snap-1",
      destination: "rondo",
      list_name: "fans",
    });

    await client.previewQuery("src", "SELECT 1", "marketing");
    expect(JSON.parse(calls[4]?.body ?? "")).toEqual({
      source_id: "src",
      query: "SELECT 1",
      purpose: "marketing",
    });

    expect(await client.describeSource("src 1")).toEqual({ datasets: [] });
    expect(await client.getDataset("src", "contacts")).toEqual({ columns: [] });
    expect(await client.listDestinations()).toEqual([]);
    for (const call of calls) {
      expect(call.headers.get("authorization")).toBe("Bearer t");
      expect(call.headers.get("accept")).toBe("application/json");
    }
  });

  it("resolves the workspace from /me and surfaces failures", async () => {
    const { fetchImpl, calls } = fakeFetch({
      [`GET ${BASE}/api/v1/me`]: () => json({ error: { code: "unauthorized", message: "bad token" } }, 401),
    });
    const client = new Client(BASE, "bad", { fetch: fetchImpl });
    await expect(client.workspaceId()).rejects.toThrow(ApiError);
    // A failed lookup is not cached.
    await expect(client.listSources()).rejects.toMatchObject({ status: 401, code: "unauthorized" });
    expect(calls).toHaveLength(2);
  });

  it("returns null for 204 responses", async () => {
    const { fetchImpl } = fakeFetch({
      [`GET ${BASE}/api/v1/workspaces/${WS}/deliveries/empty`]: () => new Response(null, { status: 204 }),
    });
    const client = new Client(BASE, "t", { fetch: fetchImpl, workspaceId: WS });
    expect(await client.getDelivery("empty")).toBeNull();
  });
});

describe("mcpServerConfig", () => {
  it("builds the mcpServers block", () => {
    expect(mcpServerConfig("https://sealpod.example.com", "sp_agent_1")).toEqual({
      mcpServers: {
        sealpod: {
          type: "http",
          url: "https://sealpod.example.com/mcp",
          headers: { Authorization: "Bearer sp_agent_1" },
        },
      },
    });
    expect(mcpServerConfig("https://sealpod.example.com/", "t").mcpServers.sealpod.url).toBe(
      "https://sealpod.example.com/mcp",
    );
  });
});
