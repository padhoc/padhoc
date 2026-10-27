/** Byte, hex, base64 and UTF-8 helpers that work in Node and browsers alike. */

import { FormatError } from "./errors.js";

export { bytesToHex as hexEncode, hexToBytes as hexDecode } from "@noble/hashes/utils.js";

const textEncoder = new TextEncoder();
const textDecoder = new TextDecoder("utf-8", { fatal: true });

export function utf8Encode(text: string): Uint8Array {
  return textEncoder.encode(text);
}

export function utf8Decode(bytes: Uint8Array): string {
  return textDecoder.decode(bytes);
}

const B64_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
const B64_PATTERN = /^[A-Za-z0-9+/]*={0,2}$/;
const B64_LOOKUP = new Int16Array(128).fill(-1);
for (let i = 0; i < B64_ALPHABET.length; i++) {
  B64_LOOKUP[B64_ALPHABET.charCodeAt(i)] = i;
}

function b64(n: number): string {
  return B64_ALPHABET.charAt(n & 63);
}

/** Standard base64 (RFC 4648 section 4) with padding, as Python's `base64.b64encode`. */
export function base64Encode(bytes: Uint8Array): string {
  let out = "";
  let i = 0;
  for (; i + 2 < bytes.length; i += 3) {
    const n = ((bytes[i] ?? 0) << 16) | ((bytes[i + 1] ?? 0) << 8) | (bytes[i + 2] ?? 0);
    out += b64(n >> 18) + b64(n >> 12) + b64(n >> 6) + b64(n);
  }
  const remaining = bytes.length - i;
  if (remaining === 1) {
    const n = (bytes[i] ?? 0) << 16;
    out += `${b64(n >> 18)}${b64(n >> 12)}==`;
  } else if (remaining === 2) {
    const n = ((bytes[i] ?? 0) << 16) | ((bytes[i + 1] ?? 0) << 8);
    out += `${b64(n >> 18)}${b64(n >> 12)}${b64(n >> 6)}=`;
  }
  return out;
}

/**
 * Strict base64 decoding, as Python's `base64.b64decode(..., validate=True)`: only alphabet
 * characters and correct padding are accepted. Throws `FormatError` otherwise.
 */
export function base64Decode(text: string): Uint8Array {
  if (typeof text !== "string" || text.length % 4 !== 0 || !B64_PATTERN.test(text)) {
    throw new FormatError("invalid base64 data");
  }
  const padding = text.endsWith("==") ? 2 : text.endsWith("=") ? 1 : 0;
  const out = new Uint8Array((text.length / 4) * 3 - padding);
  let o = 0;
  for (let i = 0; i < text.length; i += 4) {
    const n =
      (sextet(text, i) << 18) |
      (sextet(text, i + 1) << 12) |
      (sextet(text, i + 2) << 6) |
      sextet(text, i + 3);
    out[o++] = (n >> 16) & 255;
    if (o < out.length) out[o++] = (n >> 8) & 255;
    if (o < out.length) out[o++] = n & 255;
  }
  return out;
}

function sextet(text: string, index: number): number {
  const code = text.charCodeAt(index);
  if (code === 61) return 0; // "="
  const value = code < 128 ? (B64_LOOKUP[code] ?? -1) : -1;
  if (value < 0) throw new FormatError("invalid base64 data");
  return value;
}

/** Lexicographic (unsigned bytewise) comparison, like Python's `bytes` ordering. */
export function compareBytes(a: Uint8Array, b: Uint8Array): number {
  const n = Math.min(a.length, b.length);
  for (let i = 0; i < n; i++) {
    const diff = (a[i] ?? 0) - (b[i] ?? 0);
    if (diff !== 0) return diff;
  }
  return a.length - b.length;
}

export function bytesEqual(a: Uint8Array, b: Uint8Array): boolean {
  return a.length === b.length && compareBytes(a, b) === 0;
}
