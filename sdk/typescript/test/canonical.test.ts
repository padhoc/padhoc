import { describe, expect, it } from "vitest";
import {
  canonicalJson,
  canonicalJsonString,
  compareCodePoints,
  FormatError,
  fingerprint,
} from "../src/index.js";
import { readFixture, readJsonFixture, readVectors } from "./fixtures.js";

const vectors = readVectors();

describe("canonical JSON", () => {
  it("matches every vector in vectors.json", () => {
    for (const vector of vectors.canonical_json) {
      expect(canonicalJsonString(vector.input)).toBe(vector.canonical);
      expect(canonicalJson(vector.input)).toEqual(new TextEncoder().encode(vector.canonical));
    }
  });

  it("reproduces canonical.bin byte for byte from manifest.json", () => {
    const manifest = readJsonFixture("manifest.json");
    expect(canonicalJson(manifest)).toEqual(readFixture("canonical.bin"));
  });

  it("sorts keys by code point, not by UTF-16 code unit", () => {
    // U+FFFF (one code unit) sorts before U+1F600 (a surrogate pair whose first unit is 0xD83D).
    expect(canonicalJsonString({ "\u{1F600}": 1, "\u{FFFF}": 2 })).toBe('{"\u{FFFF}":2,"\u{1F600}":1}');
    expect(compareCodePoints("\u{FFFF}", "\u{1F600}")).toBeLessThan(0);
    expect(compareCodePoints("b", "a")).toBeGreaterThan(0);
    expect(compareCodePoints("a", "ab")).toBeLessThan(0);
    expect(compareCodePoints("same", "same")).toBe(0);
  });

  it("escapes exactly like Python's json.dumps(ensure_ascii=False)", () => {
    expect(canonicalJsonString({ s: "\u0001\u001f\u007f\u{2028}é😀" })).toBe(
      '{"s":"\\u0001\\u001f\u007f\u{2028}é😀"}',
    );
    expect(canonicalJsonString({ s: '"\\\b\f\n\r\t' })).toBe('{"s":"\\"\\\\\\b\\f\\n\\r\\t"}');
  });

  it("emits nested structures without whitespace", () => {
    expect(canonicalJsonString({ z: [], a: {}, m: [1, [2, { b: null, a: true }]] })).toBe(
      '{"a":{},"m":[1,[2,{"a":true,"b":null}]],"z":[]}',
    );
    expect(canonicalJsonString(-0)).toBe("0");
    expect(canonicalJsonString(12345678901234567890n)).toBe("12345678901234567890");
  });

  it("rejects floats, NaN, unsafe integers, lone surrogates and non-plain values", () => {
    expect(() => canonicalJson({ a: 1.5 })).toThrow(FormatError);
    expect(() => canonicalJson([1, [2, 0.1]])).toThrow(/floats/);
    expect(() => canonicalJson(Number.NaN)).toThrow(FormatError);
    expect(() => canonicalJson(2 ** 60)).toThrow(/safe range/);
    expect(() => canonicalJson({ s: "\uD800" })).toThrow(/surrogate/);
    expect(() => canonicalJson({ d: new Date(0) })).toThrow(FormatError);
    expect(() => canonicalJson({ u: undefined })).toThrow(FormatError);
    expect(() => canonicalJson(new Uint8Array(2))).toThrow(FormatError);
  });
});

describe("fingerprint", () => {
  it("matches the fixture vector", () => {
    const manifest = readJsonFixture("manifest.json");
    expect(fingerprint(manifest)).toBe(vectors.fingerprint.expected);
    expect(fingerprint(manifest)).toMatch(/^sha256:[0-9a-f]{64}$/);
  });

  it("changes when the manifest is tampered with", () => {
    const tampered = readJsonFixture("manifest.tampered.json");
    expect(fingerprint(tampered)).not.toBe(vectors.fingerprint.expected);
  });
});
