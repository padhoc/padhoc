/**
 * Lazy access to Node's file system modules.
 *
 * The main entry of the package is importable in browsers (canonical JSON, signatures, membership
 * index, key normalization and the HTTP client all work there). Only `verifySnapshotDir` and
 * `fetchSnapshot` touch the file system, so they load `node:fs/promises` and `node:path` when they
 * are called instead of at import time. Bundlers are told to leave these imports alone.
 */

import { SealpodError } from "./errors.js";

export type NodeFs = typeof import("node:fs/promises");
export type NodePath = typeof import("node:path");

export interface NodeRuntime {
  fs: NodeFs;
  path: NodePath;
}

let runtime: Promise<NodeRuntime> | undefined;

export function nodeRuntime(): Promise<NodeRuntime> {
  runtime ??= (async () => {
    try {
      const [fs, path] = await Promise.all([
        import(/* @vite-ignore */ /* webpackIgnore: true */ "node:fs/promises"),
        import(/* @vite-ignore */ /* webpackIgnore: true */ "node:path"),
      ]);
      return { fs, path };
    } catch (error) {
      runtime = undefined;
      throw new SealpodError("this function needs Node.js: the file system is not available here", {
        cause: error,
      });
    }
  })();
  return runtime;
}
