/**
 * Key column normalization and validation (spec/keys.md).
 *
 * Three key types exist in v1. The rules are part of the spec because the membership index is
 * computed over the *normalized* key: a consumer who wants to ask "was this address in snapshot
 * 123?" has to normalize exactly like the server did.
 */

import { PhoneParseError, parsePhoneLikePython } from "./phone.js";

export const KeyType = {
  EMAIL: "email",
  PHONE: "phone",
  ID: "id",
} as const;
export type KeyType = (typeof KeyType)[keyof typeof KeyType];

export const NORMALIZATION_VERSION: Readonly<Record<KeyType, string>> = {
  email: "email-v1",
  phone: "phone-e164-v1",
  id: "id-v1",
};

export type NormalizationFailure = "null" | "empty" | "syntax" | "unparseable" | "invalid";

export interface NormalizedKey {
  value: string | null;
  valid: boolean;
  reason?: NormalizationFailure;
}

export interface NormalizeKeyOptions {
  /** ISO 3166-1 alpha-2 region used to parse national phone numbers, e.g. `"NL"`. */
  defaultCountry?: string | null;
}

/**
 * Characters Python's `str.strip()` and `re`'s `\s` treat as whitespace. JavaScript's `trim()`
 * and `\s` differ slightly (U+001C-U+001F, U+0085, U+FEFF), so both are spelled out here.
 */
const PY_WHITESPACE =
  "\\t\\n\\v\\f\\r\\x1c\\x1d\\x1e\\x1f \\x85\\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000";
const STRIP_RE = new RegExp(`^[${PY_WHITESPACE}]+|[${PY_WHITESPACE}]+$`, "gu");

// Deliberately permissive: one "@", a non-empty local part, a domain that contains a dot and
// no whitespace anywhere. Stricter RFC parsing rejects real addresses and helps nobody here;
// the destination (an ESP) validates deliverability.
const EMAIL_RE = new RegExp(`^[^@${PY_WHITESPACE}]+@[^@${PY_WHITESPACE}]+\\.[^@${PY_WHITESPACE}.]+$`, "u");

/** `str.strip()` with Python's notion of whitespace. */
export function pyStrip(text: string): string {
  return text.replace(STRIP_RE, "");
}

function stringify(raw: unknown): string {
  return typeof raw === "string" ? raw : String(raw);
}

function invalid(value: string | null, reason: NormalizationFailure): NormalizedKey {
  return { value, valid: false, reason };
}

export function normalizeEmail(raw: unknown): NormalizedKey {
  if (raw === null || raw === undefined) return invalid(null, "null");
  const text = pyStrip(stringify(raw)).toLowerCase();
  if (!text) return invalid(null, "empty");
  const domain = text.slice(text.lastIndexOf("@") + 1);
  if (domain.includes("..") || !EMAIL_RE.test(text)) return invalid(text, "syntax");
  return { value: text, valid: true };
}

export function normalizePhone(raw: unknown, defaultCountry?: string | null): NormalizedKey {
  if (raw === null || raw === undefined) return invalid(null, "null");
  const text = pyStrip(stringify(raw));
  if (!text) return invalid(null, "empty");
  let parsed: ReturnType<typeof parsePhoneLikePython>;
  try {
    parsed = parsePhoneLikePython(text, defaultCountry);
  } catch (error) {
    if (error instanceof PhoneParseError) return invalid(text, "unparseable");
    throw error;
  }
  if (!parsed.isValid()) return invalid(text, "invalid");
  return { value: parsed.format("E.164"), valid: true };
}

export function normalizeId(raw: unknown): NormalizedKey {
  if (raw === null || raw === undefined) return invalid(null, "null");
  const text = stringify(raw);
  if (!pyStrip(text)) return invalid(null, "empty");
  return { value: text, valid: true };
}

function toKeyType(keyType: string): KeyType {
  if (keyType === "email" || keyType === "phone" || keyType === "id") return keyType;
  throw new TypeError(`${JSON.stringify(keyType)} is not a valid KeyType`);
}

/** Normalize and validate one key value according to its type. */
export function normalizeKey(
  raw: unknown,
  keyType: KeyType | string,
  options: NormalizeKeyOptions = {},
): NormalizedKey {
  const kind = toKeyType(keyType);
  if (kind === "email") return normalizeEmail(raw);
  if (kind === "phone") return normalizePhone(raw, options.defaultCountry);
  return normalizeId(raw);
}

/** Slice by code points, like Python string slicing. */
function cp(value: string): string[] {
  return Array.from(value);
}

/** Mask a key for reports: `j***@gmail.com`, `+3161*****89`, `ab***`. */
export function maskKey(value: string | null | undefined, keyType: KeyType | string): string {
  if (value === null || value === undefined) return "∅";
  const kind = toKeyType(keyType);
  if (kind === "email" && value.includes("@")) {
    const at = value.lastIndexOf("@");
    const local = cp(value.slice(0, at));
    const domain = value.slice(at + 1);
    return `${local.slice(0, 1).join("")}***@${domain}`;
  }
  const chars = cp(value);
  if (kind === "phone") {
    if (chars.length <= 6) return "*".repeat(chars.length);
    return `${chars.slice(0, 5).join("")}${"*".repeat(chars.length - 7)}${chars.slice(-2).join("")}`;
  }
  return chars.length > 2 ? `${chars.slice(0, 2).join("")}***` : "***";
}

/** Mask a non-key PII value: first character plus stars, length hidden. */
export function maskValue(value: unknown): string {
  if (value === null || value === undefined) return "∅";
  const text = stringify(value);
  return text ? `${cp(text).slice(0, 1).join("")}***` : "";
}
