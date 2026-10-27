# @sealpod/sdk

Fetch and verify [Sealpod](https://github.com/sealpod/sealpod) snapshots from TypeScript or
JavaScript, and the reference implementation of the snapshot spec primitives: canonical JSON,
fingerprint, Ed25519 signature, key normalization and the membership index.

A sealed snapshot is a set of Parquet files plus a signed manifest. The manifest carries the
SHA-256 of every file; its canonical bytes are fingerprinted and signed with the workspace's
Ed25519 key. Anyone holding the files, the manifest and the signature can check that nothing
changed since sealing, without talking to the server.

Licensed under Apache-2.0 so any consumer can verify snapshots without depending on the AGPL
server. Behaves identically to the Python SDK (`sdk/python`); both are checked against the
cross-language fixtures in `spec/fixtures/v1`.

Requires Node 20 or newer. The spec primitives and the HTTP client also run in browsers;
`verifySnapshotDir` and `fetchSnapshot` write files and need Node.

## Install

```bash
npm install @sealpod/sdk
```

ESM and CommonJS builds are included, with type declarations.

## Verify a snapshot offline

```ts
import { verifySnapshotDir } from "@sealpod/sdk";

const result = await verifySnapshotDir("./snapshot-dir", {
  publicKey: "A6EHv/POEL4dcN0Y50vAmWfk1jCbpQ1fHdyGZBJVMbg=", // base64 workspace key
});
console.log(result.ok, result.fingerprint, result.rows, result.filesChecked);
```

`verifySnapshotDir` reads `manifest.json` and `signature.json`, checks the manifest shape,
verifies the Ed25519 signature over the canonical manifest bytes, then streams every data file
and the membership index through SHA-256 and compares sizes and digests. It rejects with a
`VerificationError` on the first mismatch and never follows a path that leaves the directory.

Pass `publicKey` to pin the workspace key you trust. Without it the key embedded in the signature
document is used, which proves integrity but not origin. Pass `requireData: false` to accept an
expired snapshot whose Parquet files were removed but whose manifest, signature and membership
index remain.

To verify a manifest and signature you already hold in memory (in a browser, for example):

```ts
import { verifySignature } from "@sealpod/sdk";

const fingerprint = verifySignature(manifest, signatureDocument, { publicKey });
```

## Fetch through a grant (service token)

```ts
import { Client } from "@sealpod/sdk";

const client = new Client("https://sealpod.example.com", process.env.SEALPOD_TOKEN);
const snapshot = await client.fetchSnapshot("5b1e…", "./out", { publicKey });
console.log(snapshot.fingerprint, snapshot.manifest.rows.count);
```

`fetchSnapshot` asks the API for a grant (`POST /api/v1/workspaces/{ws}/snapshots/{id}/grants`),
verifies the signed manifest it returns, downloads every file in `manifest.files` plus the
membership index into the destination directory while hashing, and deletes the offending file and
rejects with a `VerificationError` on any mismatch. Nothing is returned until everything checks
out. The workspace id is resolved lazily from `GET /api/v1/me`; pass `workspaceId` to skip that.

The same client exposes the agent endpoints: `listSources`, `describeSource`, `getDataset`,
`previewQuery`, `createSnapshot` (with an optional `idempotencyKey`), `getSnapshot`,
`listSnapshots`, `listDestinations`, `deliverSnapshot`, `getDelivery` and `requestGrant`.
API failures reject with an `ApiError` carrying `status`, `code`, `message` and `details` from
the `{ "error": { … } }` envelope.

## MCP configuration helper

Agents talk to Sealpod over MCP. `mcpServerConfig` returns the block to drop into an MCP host's
configuration (Claude Code, Cursor, …):

```ts
import { mcpServerConfig } from "@sealpod/sdk";

mcpServerConfig("https://sealpod.example.com", "sp_agent_…");
// {
//   mcpServers: {
//     sealpod: {
//       type: "http",
//       url: "https://sealpod.example.com/mcp",
//       headers: { Authorization: "Bearer sp_agent_…" },
//     },
//   },
// }
```

## Spec primitives

All of these run in Node and browsers (Ed25519 and SHA-256 come from `@noble/ed25519` and
`@noble/hashes`, not from WebCrypto).

```ts
import {
  canonicalJson, // Uint8Array: sorted keys, no whitespace, raw UTF-8, floats rejected
  fingerprint, // "sha256:<hex>" of the canonical bytes
  verifySignature, // throws VerificationError, returns the fingerprint
  normalizeKey, // { value, valid, reason? } for "email" | "phone" | "id"
  maskKey, // "j***@gmail.com", "+3161*****78", "ab***"
  MembershipIndex, // fromBytes / contains / containsKey / diff / size
  membershipHmac, // HMAC-SHA256(secret, utf8(normalizedKey))
} from "@sealpod/sdk";

normalizeKey("  Ada@Example.ORG ", "email"); // { value: "ada@example.org", valid: true }
normalizeKey("06 1234 5678", "phone", { defaultCountry: "NL" }); // { value: "+31612345678", valid: true }

const index = MembershipIndex.fromBytes(await readFile("membership.bin"));
index.containsKey(workspaceSecret, "ada@example.org"); // true if the address was in the snapshot
```

Phone numbers are parsed with `libphonenumber-js` (full metadata) and formatted as E.164, the
same rules the server applies. Because the membership index is computed over the normalized key,
the SDK ports the front end of Google's libphonenumber (the one the Python SDK uses) on top of
`libphonenumber-js`: candidate extraction, extension stripping, repeated `+` signs, RFC 3966
`phone-context`, and the rule that three or more letters are vanity digits (`1-800-FLOWERS`).
`parsePhoneLikePython(text, defaultCountry)` exposes that parser.

## Node entry

`@sealpod/sdk/node` re-exports everything from the main entry plus the lower-level file helpers
(`sha256File`, `safeJoin`) for code that wants to state its Node dependency explicitly.

## Development

```bash
npm install
npm run typecheck   # tsc --noEmit
npm test            # vitest against ../../spec/fixtures/v1
npm run check       # biome lint + format
npm run build       # tsup: dist/index.{js,cjs,d.ts,d.cts} and dist/node.*
```
