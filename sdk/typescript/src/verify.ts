/** Offline verification of a snapshot directory (Node only). */

import { sha256 } from "@noble/hashes/sha2.js";
import { hexEncode } from "./encoding.js";
import { FormatError, VerificationError } from "./errors.js";
import { type Manifest, validateManifestShape } from "./manifest.js";
import { type NodeRuntime, nodeRuntime } from "./node-runtime.js";
import { verifySignature } from "./signing.js";

export const MANIFEST_FILE = "manifest.json";
export const SIGNATURE_FILE = "signature.json";

const CHUNK_SIZE = 1024 * 1024;

export interface VerifySnapshotOptions {
  /** Base64 Ed25519 public key of the workspace to pin. Without it integrity is verified, origin is not. */
  publicKey?: string | null;
  /**
   * When `false`, accept an expired snapshot whose Parquet files were removed but whose manifest,
   * signature and membership index remain. Defaults to `true`.
   */
  requireData?: boolean;
}

export interface VerificationResult {
  ok: true;
  fingerprint: string;
  snapshotId: string;
  rows: number;
  filesChecked: string[];
  membershipChecked: boolean;
  manifest: Manifest;
}

/** SHA-256 of a file, streamed in 1 MiB chunks. Returns lowercase hex. */
export async function sha256File(filePath: string): Promise<string> {
  const { fs } = await nodeRuntime();
  const handle = await fs.open(filePath, "r");
  try {
    const hasher = sha256.create();
    const buffer = new Uint8Array(CHUNK_SIZE);
    for (;;) {
      const { bytesRead } = await handle.read(buffer, 0, buffer.length, null);
      if (bytesRead === 0) break;
      hasher.update(buffer.subarray(0, bytesRead));
    }
    return hexEncode(hasher.digest());
  } finally {
    await handle.close();
  }
}

async function realpathOrSelf(fs: NodeRuntime["fs"], target: string): Promise<string> {
  try {
    return await fs.realpath(target);
  } catch {
    return target;
  }
}

/**
 * Resolve `relative` inside `root`, refusing anything that escapes it (absolute paths, `..`
 * segments, symlinks pointing outside).
 */
export async function safeJoin(root: string, relative: string): Promise<string> {
  const { fs, path } = await nodeRuntime();
  const rootReal = await realpathOrSelf(fs, path.resolve(root));
  const candidate = await realpathOrSelf(fs, path.resolve(rootReal, relative));
  const rel = path.relative(rootReal, candidate);
  if (rel === ".." || rel.startsWith(`..${path.sep}`) || path.isAbsolute(rel)) {
    throw new VerificationError(`manifest references a path outside the snapshot: ${relative}`);
  }
  return candidate;
}

async function statOrNull(fs: NodeRuntime["fs"], target: string) {
  try {
    return await fs.stat(target);
  } catch {
    return null;
  }
}

/**
 * Verify manifest signature and every file hash in `directory`.
 *
 * Resolves with the verification result; rejects with `VerificationError` on any mismatch.
 */
export async function verifySnapshotDir(
  directory: string,
  options: VerifySnapshotOptions = {},
): Promise<VerificationResult> {
  const { fs, path } = await nodeRuntime();
  const requireData = options.requireData ?? true;
  const root = path.resolve(directory);
  const manifestPath = path.join(root, MANIFEST_FILE);
  const signaturePath = path.join(root, SIGNATURE_FILE);
  const [manifestStat, signatureStat] = await Promise.all([
    statOrNull(fs, manifestPath),
    statOrNull(fs, signaturePath),
  ]);
  if (!manifestStat?.isFile() || !signatureStat?.isFile()) {
    throw new VerificationError(`${MANIFEST_FILE} and ${SIGNATURE_FILE} are required in ${root}`);
  }

  const manifest: unknown = JSON.parse(await fs.readFile(manifestPath, "utf8"));
  const signatureDoc: unknown = JSON.parse(await fs.readFile(signaturePath, "utf8"));
  try {
    validateManifestShape(manifest);
  } catch (error) {
    if (error instanceof FormatError) throw new VerificationError(error.message, { cause: error });
    throw error;
  }

  const fingerprint = verifySignature(manifest, signatureDoc, { publicKey: options.publicKey });

  const checked: string[] = [];
  for (const entry of manifest.files) {
    const relPath = String(entry.path);
    const target = await safeJoin(root, relPath);
    const stat = await statOrNull(fs, target);
    if (!stat?.isFile()) {
      if (requireData) throw new VerificationError(`missing data file ${relPath}`);
      continue;
    }
    if (stat.size !== Number(entry.size)) {
      throw new VerificationError(`size mismatch for ${relPath}`);
    }
    if ((await sha256File(target)) !== entry.sha256) {
      throw new VerificationError(`hash mismatch for ${relPath}`);
    }
    checked.push(relPath);
  }

  let membershipChecked = false;
  const index = manifest.membership_index;
  const indexPath = await safeJoin(root, String(index.path));
  const indexStat = await statOrNull(fs, indexPath);
  if (indexStat?.isFile()) {
    if ((await sha256File(indexPath)) !== index.sha256) {
      throw new VerificationError("hash mismatch for membership index");
    }
    if (indexStat.size !== Number(index.entries) * 32) {
      throw new VerificationError("membership index size does not match entry count");
    }
    membershipChecked = true;
  } else if (requireData) {
    throw new VerificationError("missing membership index");
  }

  const rows = manifest.rows;
  if (typeof rows !== "object" || rows === null || !Object.hasOwn(rows, "count")) {
    throw new VerificationError("manifest.rows.count is missing");
  }

  return {
    ok: true,
    fingerprint,
    snapshotId: String(manifest.snapshot_id),
    rows: Number(rows.count),
    filesChecked: checked,
    membershipChecked,
    manifest,
  };
}
