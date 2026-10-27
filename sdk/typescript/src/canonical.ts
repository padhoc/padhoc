/**
 * Canonical JSON and fingerprints (spec/manifest.md, section "Canonical form").
 *
 * The canonical form is deliberately small: UTF-8, keys sorted bytewise (by code point), no
 * whitespace, no floats. It is byte-for-byte what Python produces with
 * `json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)`.
 */

import { sha256 } from "@noble/hashes/sha2.js";
import { hexEncode, utf8Encode } from "./encoding.js";
import { FormatError } from "./errors.js";

export const FINGERPRINT_PREFIX = "sha256:";

/** Values a manifest may contain. Floats are not among them. */
export type JsonValue =
  | null
  | boolean
  | number
  | bigint
  | string
  | JsonValue[]
  | { [key: string]: JsonValue };

const LONE_SURROGATE = /[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/;

/** Compare two strings by Unicode code point (equivalently: by their UTF-8 bytes). */
export function compareCodePoints(a: string, b: string): number {
  if (a === b) return 0;
  const ia = a[Symbol.iterator]();
  const ib = b[Symbol.iterator]();
  for (;;) {
    const na = ia.next();
    const nb = ib.next();
    if (na.done) return nb.done ? 0 : -1;
    if (nb.done) return 1;
    const ca = na.value.codePointAt(0) ?? 0;
    const cb = nb.value.codePointAt(0) ?? 0;
    if (ca !== cb) return ca - cb;
  }
}

function encodeString(value: string): string {
  if (LONE_SURROGATE.test(value)) {
    throw new FormatError("strings must be well-formed Unicode (lone surrogate found)");
  }
  return JSON.stringify(value);
}

function serialize(value: unknown, out: string[]): void {
  if (value === null) {
    out.push("null");
    return;
  }
  switch (typeof value) {
    case "boolean":
      out.push(value ? "true" : "false");
      return;
    case "string":
      out.push(encodeString(value));
      return;
    case "number":
      if (!Number.isFinite(value)) {
        throw new FormatError("manifests must not contain NaN or Infinity");
      }
      if (!Number.isInteger(value)) {
        throw new FormatError("manifests must not contain floats; use integers or strings");
      }
      if (!Number.isSafeInteger(value)) {
        throw new FormatError("integer is outside the safe range; use a bigint");
      }
      out.push(String(value));
      return;
    case "bigint":
      out.push(value.toString());
      return;
    case "object": {
      if (Array.isArray(value)) {
        out.push("[");
        for (let i = 0; i < value.length; i++) {
          if (i > 0) out.push(",");
          serialize(value[i], out);
        }
        out.push("]");
        return;
      }
      const proto = Object.getPrototypeOf(value);
      if (proto !== Object.prototype && proto !== null) {
        throw new FormatError(
          "manifests may only contain plain objects, arrays, strings, integers, booleans and null",
        );
      }
      const keys = Object.keys(value).sort(compareCodePoints);
      out.push("{");
      for (let i = 0; i < keys.length; i++) {
        const key = keys[i] ?? "";
        if (i > 0) out.push(",");
        out.push(encodeString(key), ":");
        serialize((value as Record<string, unknown>)[key], out);
      }
      out.push("}");
      return;
    }
    default:
      throw new FormatError(`manifests cannot contain values of type ${typeof value}`);
  }
}

/** Serialize `value` to its canonical form as a string. */
export function canonicalJsonString(value: unknown): string {
  const out: string[] = [];
  serialize(value, out);
  return out.join("");
}

/** Serialize `value` to its canonical byte form (UTF-8). */
export function canonicalJson(value: unknown): Uint8Array {
  return utf8Encode(canonicalJsonString(value));
}

export function sha256Hex(data: Uint8Array): string {
  return hexEncode(sha256(data));
}

/** Return `sha256:<hex>` of the canonical manifest bytes. */
export function fingerprint(manifest: unknown): string {
  return `${FINGERPRINT_PREFIX}${sha256Hex(canonicalJson(manifest))}`;
}
