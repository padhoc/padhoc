import { describe, expect, it } from "vitest";
import { KeyType, maskKey, maskValue, NORMALIZATION_VERSION, normalizeKey, pyStrip } from "../src/index.js";
import { readVectors } from "./fixtures.js";

const vectors = readVectors().key_normalization;

describe("normalizeKey", () => {
  it.each(vectors.map((vector) => [vector.type, vector.input, vector] as const))(
    "matches vector %s %j",
    (_type, _input, vector) => {
      const result = normalizeKey(vector.input, vector.type, { defaultCountry: vector.default_country });
      expect(result.value).toBe(vector.normalized);
      expect(result.valid).toBe(vector.valid);
      if (vector.valid) expect(result.reason).toBeUndefined();
      else expect(result.reason).toBeDefined();
    },
  );

  it("reports why an email is rejected", () => {
    expect(normalizeKey(null, "email")).toEqual({ value: null, valid: false, reason: "null" });
    expect(normalizeKey(undefined, "email")).toEqual({ value: null, valid: false, reason: "null" });
    expect(normalizeKey("   ", "email")).toEqual({ value: null, valid: false, reason: "empty" });
    expect(normalizeKey("a@b", "email")).toEqual({ value: "a@b", valid: false, reason: "syntax" });
    expect(normalizeKey("has space@example.org", "email")).toMatchObject({ valid: false, reason: "syntax" });
    expect(normalizeKey("a@b.c.", "email")).toMatchObject({ valid: false, reason: "syntax" });
    expect(normalizeKey("ÜMLAUT@Example.org", "email")).toEqual({ value: "ümlaut@example.org", valid: true });
    expect(normalizeKey(42, "email")).toEqual({ value: "42", valid: false, reason: "syntax" });
  });

  it("strips Python's whitespace set, not only JavaScript's", () => {
    expect(pyStrip("\u001f\u0085 x \u{3000}")).toBe("x");
    expect(pyStrip("\u{FEFF}x")).toBe("\u{FEFF}x");
    expect(normalizeKey("\u{00A0}Ada@Example.org\u{2028}", "email")).toEqual({
      value: "ada@example.org",
      valid: true,
    });
    expect(normalizeKey("ada\u{00A0}@example.org", "email")).toMatchObject({
      valid: false,
      reason: "syntax",
    });
  });

  it("reports why a phone number is rejected", () => {
    expect(normalizeKey(null, "phone")).toEqual({ value: null, valid: false, reason: "null" });
    expect(normalizeKey(" ", "phone")).toEqual({ value: null, valid: false, reason: "empty" });
    expect(normalizeKey("abc", "phone", { defaultCountry: "NL" })).toEqual({
      value: "abc",
      valid: false,
      reason: "unparseable",
    });
    expect(normalizeKey("06 1234 5678", "phone")).toEqual({
      value: "06 1234 5678",
      valid: false,
      reason: "unparseable",
    });
    expect(normalizeKey("+31 6 12345678", "phone")).toEqual({ value: "+31612345678", valid: true });
    expect(normalizeKey("+31 6 1234", "phone")).toMatchObject({ valid: false, reason: "invalid" });
  });

  it("keeps ids as they are", () => {
    expect(normalizeKey(null, "id")).toEqual({ value: null, valid: false, reason: "null" });
    expect(normalizeKey("\t\n", "id")).toEqual({ value: null, valid: false, reason: "empty" });
    expect(normalizeKey(" 42 ", KeyType.ID)).toEqual({ value: " 42 ", valid: true });
    expect(normalizeKey(42, "id")).toEqual({ value: "42", valid: true });
  });

  it("rejects unknown key types", () => {
    expect(() => normalizeKey("x", "uuid")).toThrow(TypeError);
    expect(NORMALIZATION_VERSION).toEqual({ email: "email-v1", phone: "phone-e164-v1", id: "id-v1" });
  });
});

describe("maskKey", () => {
  it("masks like the Python SDK", () => {
    expect(maskKey("john@gmail.com", "email")).toBe("j***@gmail.com");
    expect(maskKey("a@b@c.org", "email")).toBe("a***@c.org");
    expect(maskKey("ümlaut@example.org", "email")).toBe("ü***@example.org");
    expect(maskKey("not-an-email", "email")).toBe("no***");
    expect(maskKey("+31612345678", "phone")).toBe("+3161*****78");
    expect(maskKey("+3161", "phone")).toBe("*****");
    expect(maskKey("1234567", "phone")).toBe("1234567");
    expect(maskKey("abc", "id")).toBe("ab***");
    expect(maskKey("ab", "id")).toBe("***");
    expect(maskKey("", "id")).toBe("***");
    expect(maskKey(null, "id")).toBe("∅");
    expect(maskKey(undefined, "email")).toBe("∅");
    expect(() => maskKey("x", "nope")).toThrow(TypeError);
  });

  it("masks non-key values", () => {
    expect(maskValue("Ada")).toBe("A***");
    expect(maskValue("😀 face")).toBe("😀***");
    expect(maskValue("")).toBe("");
    expect(maskValue(null)).toBe("∅");
    expect(maskValue(12)).toBe("1***");
  });
});
