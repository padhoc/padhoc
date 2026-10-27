/** Ed25519 manifest signatures (spec/signature.md). */

import * as ed from "@noble/ed25519";
import { sha256, sha512 } from "@noble/hashes/sha2.js";
import { canonicalJson, fingerprint } from "./canonical.js";
import { base64Decode, base64Encode, hexEncode } from "./encoding.js";
import { VerificationError } from "./errors.js";

export const SIGNATURE_VERSION = "1.0";
export const ALGORITHM = "ed25519";

export interface SignatureDocument {
  sealpod_signature_version: string;
  algorithm: string;
  /** First 16 hex characters of SHA-256 over the raw public key. */
  key_id: string;
  /** Base64 of the raw 32-byte Ed25519 public key. */
  public_key: string;
  /** `sha256:<hex>` of the canonical manifest bytes. */
  fingerprint: string;
  /** Base64 of the 64-byte Ed25519 signature over the canonical manifest bytes. */
  signature: string;
}

export interface VerifySignatureOptions {
  /**
   * Base64 (raw 32 bytes) public key of the workspace the caller trusts. When omitted the key
   * embedded in the document is used, which proves integrity but not origin; callers who care
   * about origin should always pin.
   */
  publicKey?: string | null;
}

function ensureSha512(): void {
  if (ed.hashes.sha512 === undefined) {
    ed.hashes.sha512 = sha512;
  }
}

/** Short stable identifier of a public key: first 16 hex chars of its SHA-256. */
export function keyIdFor(publicKeyRaw: Uint8Array): string {
  return hexEncode(sha256(publicKeyRaw)).slice(0, 16);
}

export function encodePublicKey(publicKeyRaw: Uint8Array): string {
  return base64Encode(publicKeyRaw);
}

/** Decode a base64 public key into its raw 32 bytes. Throws `VerificationError` when malformed. */
export function decodePublicKey(encoded: string): Uint8Array {
  let raw: Uint8Array;
  try {
    raw = base64Decode(encoded);
  } catch (error) {
    throw new VerificationError(`invalid public key: ${(error as Error).message}`, { cause: error });
  }
  if (raw.length !== 32) {
    throw new VerificationError(`invalid public key: expected 32 bytes, got ${raw.length}`);
  }
  return raw;
}

/** Derive the raw public key from a 32-byte Ed25519 private key seed. */
export function publicKeyFromPrivate(privateKey: Uint8Array): Uint8Array {
  ensureSha512();
  return ed.getPublicKey(privateKey);
}

/** Sign the canonical form of `manifest` with a 32-byte Ed25519 private key (seed). */
export function signManifest(manifest: unknown, privateKey: Uint8Array): SignatureDocument {
  ensureSha512();
  const payload = canonicalJson(manifest);
  const signature = ed.sign(payload, privateKey);
  const publicKey = ed.getPublicKey(privateKey);
  return {
    sealpod_signature_version: SIGNATURE_VERSION,
    algorithm: ALGORITHM,
    key_id: keyIdFor(publicKey),
    public_key: base64Encode(publicKey),
    fingerprint: fingerprint(manifest),
    signature: base64Encode(signature),
  };
}

function field(doc: Record<string, unknown>, name: string): unknown {
  return Object.hasOwn(doc, name) ? doc[name] : undefined;
}

/**
 * Verify `signatureDoc` against `manifest`.
 *
 * Returns the fingerprint on success and throws `VerificationError` otherwise.
 */
export function verifySignature(
  manifest: unknown,
  signatureDoc: unknown,
  options: VerifySignatureOptions = {},
): string {
  if (typeof signatureDoc !== "object" || signatureDoc === null || Array.isArray(signatureDoc)) {
    throw new VerificationError("signature document must be a JSON object");
  }
  const doc = signatureDoc as Record<string, unknown>;
  const algorithm = field(doc, "algorithm");
  if (algorithm !== ALGORITHM) {
    throw new VerificationError(`unsupported signature algorithm: ${JSON.stringify(algorithm ?? null)}`);
  }
  const embedded = field(doc, "public_key");
  if (typeof embedded !== "string") {
    throw new VerificationError("signature document has no public key");
  }
  const pinned = options.publicKey;
  if (pinned !== undefined && pinned !== null && pinned !== embedded) {
    throw new VerificationError("signature public key does not match the pinned workspace key");
  }

  const expected = fingerprint(manifest);
  const claimed = field(doc, "fingerprint");
  if (claimed !== expected) {
    throw new VerificationError(
      `fingerprint mismatch: manifest is ${expected}, signature says ${String(claimed ?? null)}`,
    );
  }
  const key = decodePublicKey(embedded);
  ensureSha512();
  let valid = false;
  try {
    const signature = base64Decode(String(field(doc, "signature") ?? ""));
    valid = ed.verify(signature, canonicalJson(manifest), key, { zip215: false });
  } catch (error) {
    throw new VerificationError("manifest signature is invalid", { cause: error });
  }
  if (!valid) {
    throw new VerificationError("manifest signature is invalid");
  }
  return expected;
}
