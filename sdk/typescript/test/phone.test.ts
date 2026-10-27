import { describe, expect, it } from "vitest";
import { normalizeKey, PhoneParseError, parsePhoneLikePython } from "../src/index.js";
import {
  buildNationalNumberForParsing,
  extractPossibleNumber,
  isViablePhoneNumber,
  normalizePhoneDigits,
  stripExtension,
} from "../src/phone.js";

/** Expected values were produced by Python `phonenumbers` 9.x via the sealpod reference SDK. */
const CASES: [input: string, country: string | null, value: string, valid: boolean][] = [
  ["06 1234 5678", "NL", "+31612345678", true],
  ["+1 (415) 555-2671", "NL", "+14155552671", true],
  ["12345", "NL", "12345", false],
  ["+1 800 FLOWERS", null, "+18003569377", true],
  ["1-800-FLOWERS", "US", "+18003569377", true],
  ["+1 800 GOOG 411", "NL", "+18004664411", true],
  ["++31612345678", null, "+31612345678", true],
  ["+ 31 6 12345678", null, "+31612345678", true],
  ["＋３１６１２３４５６７８", null, "+31612345678", true],
  ["٠٦١٢٣٤٥٦٧٨", "NL", "+31612345678", true],
  ["Call +31 6 12345678 now", "NL", "Call +31 6 12345678 now", false],
  ["+31612345678abc", "NL", "+31612345678abc", false],
  ["+31 6 12345678 ab", "NL", "+31612345678", true],
  ["+31 6 12345678 ext. 12", null, "+31612345678", true],
  ["+1 415 555 2671 ext 1234", null, "+14155552671", true],
  ["+31 6 12345678,,12", null, "+31612345678", true],
  ["+31 6 12345678 - 12#", null, "+31612345678", true],
  ["+31 6 12345678 доб. 12", null, "+31612345678", true],
  ["(530) 583-6985 x302/x2303", "US", "+15305836985", true],
  ["tel:+31-6-12345678;ext=12", null, "+31612345678", true],
  ["tel:0612345678;phone-context=+31", null, "+31612345678", true],
  ["tel:0612345678;phone-context=example.com", "NL", "+31612345678", true],
  ["tel:+31612345678;isub=1234", null, "+31612345678", true],
  ["0031612345678", "NL", "+31612345678", true],
  ["+0031612345678", "NL", "+31612345678", true],
  ["+0612345678", "NL", "+0612345678", false],
  ["011 44 20 7946 0958", "US", "+442079460958", true],
  ["1 650 253 0000", "US", "+16502530000", true],
  ["0612345678", null, "0612345678", false],
  ["0612345678", "nl", "0612345678", false],
  ["+31612345678", "nl", "+31612345678", true],
  ["abc", "NL", "abc", false],
  ["+", "NL", "+", false],
  ["1x2", "NL", "1x2", false],
];

describe("phone normalization matches Python phonenumbers", () => {
  it.each(CASES)("%j with %j", (input, country, value, valid) => {
    const result = normalizeKey(input, "phone", { defaultCountry: country });
    expect(result.value).toBe(value);
    expect(result.valid).toBe(valid);
  });

  it("distinguishes unparseable from invalid", () => {
    expect(normalizeKey("abc", "phone", { defaultCountry: "NL" }).reason).toBe("unparseable");
    expect(normalizeKey("0612345678", "phone").reason).toBe("unparseable");
    expect(normalizeKey("+0612345678", "phone", { defaultCountry: "NL" }).reason).toBe("unparseable");
    expect(normalizeKey("12345", "phone", { defaultCountry: "NL" }).reason).toBe("invalid");
    expect(normalizeKey("Call +31 6 12345678 now", "phone", { defaultCountry: "NL" }).reason).toBe("invalid");
    expect(normalizeKey("x".repeat(251), "phone", { defaultCountry: "NL" }).reason).toBe("unparseable");
  });

  it("exposes the parser for callers who need the extension or country", () => {
    const parsed = parsePhoneLikePython("+31 6 12345678 ext. 12");
    expect(parsed.number).toBe("+31612345678");
    expect(parsed.country).toBe("NL");
    expect(() => parsePhoneLikePython("abc")).toThrow(PhoneParseError);
    expect(() => parsePhoneLikePython("0612345678")).toThrow(/INVALID_COUNTRY_CODE/);
  });
});

describe("phone front-end helpers", () => {
  it("extracts possible numbers like Python", () => {
    expect(extractPossibleNumber("Tel: +31 6 12345678!")).toBe("+31 6 12345678");
    expect(extractPossibleNumber("(530) 583-6985 x302/x2303")).toBe("530) 583-6985 x302");
    expect(extractPossibleNumber("no digits here")).toBe("");
    expect(extractPossibleNumber("0612345678#")).toBe("0612345678#");
  });

  it("checks viability", () => {
    expect(isViablePhoneNumber("15")).toBe(true);
    expect(isViablePhoneNumber("1")).toBe(false);
    expect(isViablePhoneNumber("++31 (6) 123-456")).toBe(true);
    expect(isViablePhoneNumber("+31 6 12345678 ext. 12")).toBe(true);
    expect(isViablePhoneNumber("abc")).toBe(false);
  });

  it("normalizes digits with the three-letter vanity rule", () => {
    expect(normalizePhoneDigits("1 800 FLOWERS")).toBe("18003569377");
    expect(normalizePhoneDigits("1 800 ab 12")).toBe("180012");
    expect(normalizePhoneDigits("６１２３４５６７８")).toBe("612345678");
    expect(normalizePhoneDigits("+31 (0)6-12345678")).toBe("310612345678");
  });

  it("strips extensions only when the rest is viable", () => {
    expect(stripExtension("+31 6 12345678 ext. 12")).toBe("+31 6 12345678");
    expect(stripExtension("+31 6 12345678 x12#")).toBe("+31 6 12345678");
    expect(stripExtension("12 ext 12")).toBe("12");
    expect(stripExtension("x 12")).toBe("x 12");
    expect(stripExtension("+31 6 12345678")).toBe("+31 6 12345678");
  });

  it("handles RFC 3966 phone-context and isub", () => {
    expect(buildNationalNumberForParsing("tel:0612345678;phone-context=+31")).toBe("+310612345678");
    expect(buildNationalNumberForParsing("tel:0612345678;phone-context=example.com")).toBe("0612345678");
    expect(buildNationalNumberForParsing("tel:+31612345678;isub=1234")).toBe("+31612345678");
    expect(() => buildNationalNumberForParsing("tel:0612345678;phone-context=")).toThrow(PhoneParseError);
    expect(() => buildNationalNumberForParsing("tel:0612345678;phone-context=!!")).toThrow(/NOT_A_NUMBER/);
  });
});
