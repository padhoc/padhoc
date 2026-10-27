/**
 * Node-only entry (`@sealpod/sdk/node`).
 *
 * Everything from the main entry plus the file-system helpers. The main entry already exposes
 * `verifySnapshotDir` and `fetchSnapshot` (they load `node:fs` lazily); this entry exists for
 * code that wants to state its Node dependency explicitly and for the lower-level helpers.
 */

export * from "./index.js";
export { safeJoin, sha256File } from "./verify.js";
