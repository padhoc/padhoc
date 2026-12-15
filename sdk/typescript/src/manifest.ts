/** Light structural validation of a manifest (the JSON Schema in spec/ is authoritative). */

import { FormatError } from "./errors.js";

export const MANIFEST_VERSION = "1.1";

export const REQUIRED_TOP_LEVEL = [
  "padhoc_manifest_version",
  "snapshot_id",
  "workspace_id",
  "created_at",
  "sealed_at",
  "source",
  "purpose",
  "query",
  "key",
  "dedupe",
  "schema",
  "rows",
  "files",
  "membership_index",
  "retention",
] as const;

export const REQUIRED_FILE_FIELDS = ["path", "sha256", "size", "rows", "format"] as const;
export const REQUIRED_MEMBERSHIP_FIELDS = ["path", "sha256", "entries", "algorithm"] as const;

export interface ManifestFile {
  path: string;
  sha256: string;
  size: number;
  rows: number;
  format: string;
  [key: string]: unknown;
}

export interface ManifestMembershipIndex {
  path: string;
  sha256: string;
  entries: number;
  algorithm: string;
  [key: string]: unknown;
}

/**
 * Since spec 1.1: a file of rows (one row per row of a dataset, such as order lines). The
 * membership index then holds one entry per person named, so `entries` can be below `rows.count`.
 */
export interface ManifestGrain {
  per: "row";
  dataset: string;
  row_column: string;
  /** The columns that may leave; the key and the row column stay in the snapshot. */
  columns: string[];
  [key: string]: unknown;
}

export interface Manifest {
  padhoc_manifest_version: string;
  snapshot_id: string;
  workspace_id: string;
  created_at: string;
  sealed_at: string;
  source: Record<string, unknown>;
  purpose: string;
  query: Record<string, unknown>;
  key: {
    column?: string;
    type?: string;
    normalization?: string;
    default_country?: string | null;
    [key: string]: unknown;
  };
  dedupe: Record<string, unknown>;
  schema: Record<string, unknown>;
  rows: { count: number; [key: string]: unknown };
  files: ManifestFile[];
  membership_index: ManifestMembershipIndex;
  retention: Record<string, unknown>;
  grain?: ManifestGrain;
  [key: string]: unknown;
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** Throw `FormatError` when required fields are missing or malformed. */
export function validateManifestShape(manifest: unknown): asserts manifest is Manifest {
  if (!isObject(manifest)) {
    throw new FormatError("manifest must be a JSON object");
  }
  const missing = REQUIRED_TOP_LEVEL.filter((key) => !Object.hasOwn(manifest, key));
  if (missing.length > 0) {
    throw new FormatError(`manifest is missing fields: ${missing.join(", ")}`);
  }
  const version = String(manifest.padhoc_manifest_version);
  if (version.split(".")[0] !== MANIFEST_VERSION.split(".")[0]) {
    throw new FormatError(`unsupported manifest version ${version}`);
  }
  const files = manifest.files;
  if (!Array.isArray(files)) {
    throw new FormatError("manifest.files must be a list");
  }
  for (const entry of files) {
    if (!isObject(entry)) {
      throw new FormatError("manifest.files entries must be objects");
    }
    for (const field of REQUIRED_FILE_FIELDS) {
      if (!Object.hasOwn(entry, field)) {
        throw new FormatError(`manifest.files entry is missing ${field}`);
      }
    }
  }
  const index = manifest.membership_index;
  if (!isObject(index)) {
    throw new FormatError("manifest.membership_index must be an object");
  }
  for (const field of REQUIRED_MEMBERSHIP_FIELDS) {
    if (!Object.hasOwn(index, field)) {
      throw new FormatError(`manifest.membership_index is missing ${field}`);
    }
  }
}
