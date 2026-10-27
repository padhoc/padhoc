/**
 * Phone number parsing that behaves like Python's `phonenumbers.parse` (Google's libphonenumber).
 *
 * `libphonenumber-js` implements the same country-code, national-prefix and validity logic as
 * libphonenumber but has a lighter front end: it never maps vanity letters to keypad digits, it
 * allows a single leading "+" only and it extracts candidates slightly differently. The spec says
 * a normalized phone key is whatever libphonenumber produces, so this module ports the Python
 * front end (candidate extraction, viability check, extension stripping, "+" handling and the
 * three-letter vanity rule) and hands libphonenumber-js a clean digit string.
 */

import {
  type CountryCode,
  getCountryCallingCode,
  isSupportedCountry,
  ParseError,
  type PhoneNumber,
  parseDigits,
  parsePhoneNumberWithError,
} from "libphonenumber-js/max";

const MAX_INPUT_STRING_LENGTH = 250;
const MIN_LENGTH_FOR_NSN = 2;

const PLUS_CHARS = "+\u{FF0B}";
const DIGITS = "\\p{Nd}";
const STAR_SIGN = "*";
const VALID_ALPHA = "A-Za-z";
const VALID_PUNCTUATION =
  "-x\u{2010}-\u{2015}\u{2212}\u{30FC}\u{FF0D}-\u{FF0F} \u{00A0}\u{00AD}\u{200B}\u{2060}\u{3000}()\u{FF08}\u{FF09}\u{FF3B}\u{FF3D}.\\[\\]/~\u{2053}\u{223C}\u{FF5E}";

const LEADING_PLUS_CHARS = new RegExp(`^[${PLUS_CHARS}]+`, "u");
const VALID_START_CHAR = new RegExp(`[${PLUS_CHARS}${DIGITS}]`, "u");
/** Java `[[\P{N}&&\P{L}]&&[^#]]+$`: trailing characters that are neither letters, digits nor "#". */
const UNWANTED_END_CHARS = /[^#\p{L}\p{N}]+$/u;
const SECOND_NUMBER_START = /[\\/] *x/;
/** Three or more ASCII letters (Python's `fullmatch` with `.` that does not cross newlines). */
const VALID_ALPHA_PHONE = /^(?:[^\n]*?[A-Za-z]){3}[^\n]*$/;

function extnDigits(maxLength: number): string {
  return `(${DIGITS}{1,${maxLength}})`;
}

function createExtnPatternForParsing(): string {
  const extLimitAfterExplicitLabel = 20;
  const extLimitAfterLikelyLabel = 15;
  const extLimitAfterAmbiguousChar = 9;
  const extLimitWhenNotSure = 6;
  const possibleSeparatorsBetweenNumberAndExtLabel = "[ \u{00A0}\\t,]*";
  const possibleCharsAfterExtLabel = "[:\\.\u{FF0E}]?[ \u{00A0}\\t,-]*";
  const optionalExtnSuffix = "#?";
  const explicitExtLabels =
    "(?:e?xt(?:ensi(?:o\u{0301}?|\u{00F3}))?n?|\u{FF45}?\u{FF58}\u{FF54}\u{FF4E}?|\u{0434}\u{043E}\u{0431}|anexo)";
  const ambiguousExtLabels = "(?:[x\u{FF58}#\u{FF03}~\u{FF5E}]|int|\u{FF49}\u{FF4E}\u{FF54})";
  const ambiguousSeparator = "[- ]+";
  const rfcExtn = `;ext=${extnDigits(extLimitAfterExplicitLabel)}`;
  const explicitExtn =
    possibleSeparatorsBetweenNumberAndExtLabel +
    explicitExtLabels +
    possibleCharsAfterExtLabel +
    extnDigits(extLimitAfterExplicitLabel) +
    optionalExtnSuffix;
  const ambiguousExtn =
    possibleSeparatorsBetweenNumberAndExtLabel +
    ambiguousExtLabels +
    possibleCharsAfterExtLabel +
    extnDigits(extLimitAfterAmbiguousChar) +
    optionalExtnSuffix;
  const americanStyleExtnWithSuffix = `${ambiguousSeparator}${extnDigits(extLimitWhenNotSure)}#`;
  const possibleSeparatorsNumberExtLabelNoComma = "[ \u{00A0}\\t]*";
  const autoDiallingAndExtLabelsFound = "(?:,{2}|;)";
  const autoDiallingExtn =
    possibleSeparatorsNumberExtLabelNoComma +
    autoDiallingAndExtLabelsFound +
    possibleCharsAfterExtLabel +
    extnDigits(extLimitAfterLikelyLabel) +
    optionalExtnSuffix;
  const onlyCommasExtn = `${possibleSeparatorsNumberExtLabelNoComma}(?:,)+${possibleCharsAfterExtLabel}${extnDigits(
    extLimitAfterAmbiguousChar,
  )}${optionalExtnSuffix}`;
  return [
    rfcExtn,
    explicitExtn,
    ambiguousExtn,
    americanStyleExtnWithSuffix,
    autoDiallingExtn,
    onlyCommasExtn,
  ].join("|");
}

const EXTN_PATTERNS_FOR_PARSING = createExtnPatternForParsing();
const EXTN_PATTERN = new RegExp(`(?:${EXTN_PATTERNS_FOR_PARSING})$`, "iu");
const VALID_PHONE_NUMBER =
  `${DIGITS}{${MIN_LENGTH_FOR_NSN}}|` +
  `[${PLUS_CHARS}]*(?:[${VALID_PUNCTUATION}${STAR_SIGN}]*${DIGITS}){3,}` +
  `[${VALID_PUNCTUATION}${STAR_SIGN}${VALID_ALPHA}${DIGITS}]*(?:${EXTN_PATTERNS_FOR_PARSING})?`;
const VALID_PHONE_NUMBER_PATTERN = new RegExp(`^(?:${VALID_PHONE_NUMBER})$`, "iu");

const RFC3966_PREFIX = "tel:";
const RFC3966_PHONE_CONTEXT = ";phone-context=";
const RFC3966_ISDN_SUBADDRESS = ";isub=";
const RFC3966_GLOBAL_NUMBER_DIGITS = new RegExp(
  `^\\+(?:${DIGITS}|[\\-\\.\\(\\)]?)*${DIGITS}(?:${DIGITS}|[\\-\\.\\(\\)]?)*$`,
  "u",
);
const RFC3966_DOMAINNAME = new RegExp(
  `^(?:[${VALID_ALPHA}${DIGITS}]+(?:-*[${VALID_ALPHA}${DIGITS}])*\\.)*[${VALID_ALPHA}]+(?:-*[${VALID_ALPHA}${DIGITS}])*\\.?$`,
  "u",
);

/** ITU E.161 keypad mapping used for vanity numbers, plus ASCII digits. */
const ALPHA_PHONE_MAPPINGS: Record<string, string> = {
  A: "2",
  B: "2",
  C: "2",
  D: "3",
  E: "3",
  F: "3",
  G: "4",
  H: "4",
  I: "4",
  J: "5",
  K: "5",
  L: "5",
  M: "6",
  N: "6",
  O: "6",
  P: "7",
  Q: "7",
  R: "7",
  S: "7",
  T: "8",
  U: "8",
  V: "8",
  W: "9",
  X: "9",
  Y: "9",
  Z: "9",
  0: "0",
  1: "1",
  2: "2",
  3: "3",
  4: "4",
  5: "5",
  6: "6",
  7: "7",
  8: "8",
  9: "9",
};

export class PhoneParseError extends Error {
  readonly code: string;
  constructor(code: string) {
    super(code);
    this.name = "PhoneParseError";
    this.code = code;
  }
}

/** Python `_extract_possible_number`. */
export function extractPossibleNumber(text: string): string {
  const start = text.search(VALID_START_CHAR);
  if (start < 0) return "";
  let number = text.slice(start);
  const trailing = UNWANTED_END_CHARS.exec(number);
  if (trailing) number = number.slice(0, trailing.index);
  const second = SECOND_NUMBER_START.exec(number);
  if (second) number = number.slice(0, second.index);
  return number;
}

/** Python `_is_viable_phone_number`. */
export function isViablePhoneNumber(number: string): boolean {
  if (number.length < MIN_LENGTH_FOR_NSN) return false;
  return VALID_PHONE_NUMBER_PATTERN.test(number);
}

/** Python `_normalize`: vanity letters become keypad digits when there are three or more. */
export function normalizePhoneDigits(number: string): string {
  if (VALID_ALPHA_PHONE.test(number)) {
    let out = "";
    for (const char of number) {
      const mapped = ALPHA_PHONE_MAPPINGS[char.toUpperCase()];
      if (mapped !== undefined) out += mapped;
    }
    return out;
  }
  return parseDigits(number);
}

/** Python `_maybe_strip_extension`: returns the number without its extension. */
export function stripExtension(number: string): string {
  const match = EXTN_PATTERN.exec(number);
  if (match && isViablePhoneNumber(number.slice(0, match.index))) {
    for (const group of match.slice(1)) {
      if (group !== undefined) return number.slice(0, match.index);
    }
  }
  return number;
}

function extractPhoneContext(text: string, index: number): string | null {
  if (index === -1) return null;
  const start = index + RFC3966_PHONE_CONTEXT.length;
  if (start >= text.length) return "";
  const end = text.indexOf(";", start);
  return end === -1 ? text.slice(start) : text.slice(start, end);
}

function isPhoneContextValid(context: string | null): boolean {
  if (context === null) return true;
  if (context.length === 0) return false;
  return RFC3966_GLOBAL_NUMBER_DIGITS.test(context) || RFC3966_DOMAINNAME.test(context);
}

/** Python `_build_national_number_for_parsing`. */
export function buildNationalNumberForParsing(text: string): string {
  const contextIndex = text.indexOf(RFC3966_PHONE_CONTEXT);
  const context = extractPhoneContext(text, contextIndex);
  if (!isPhoneContextValid(context)) throw new PhoneParseError("NOT_A_NUMBER");
  let national: string;
  if (context !== null) {
    national = context.startsWith("+") ? context : "";
    const prefixIndex = text.indexOf(RFC3966_PREFIX);
    const nationalIndex = prefixIndex >= 0 ? prefixIndex + RFC3966_PREFIX.length : 0;
    national += text.slice(nationalIndex, contextIndex);
  } else {
    national = extractPossibleNumber(text);
  }
  const isdn = national.indexOf(RFC3966_ISDN_SUBADDRESS);
  if (isdn > 0) national = national.slice(0, isdn);
  return national;
}

function parseClean(input: string, defaultCountry: CountryCode | undefined): PhoneNumber {
  return parsePhoneNumberWithError(input, { defaultCountry, extract: false });
}

/**
 * Parse `text` like `phonenumbers.parse(text, defaultCountry)`. Throws `PhoneParseError` where
 * Python raises `NumberParseException`.
 */
export function parsePhoneLikePython(text: string, defaultCountry?: string | null): PhoneNumber {
  if (text.length > MAX_INPUT_STRING_LENGTH) throw new PhoneParseError("TOO_LONG");
  let national = buildNationalNumberForParsing(text);
  if (!isViablePhoneNumber(national)) throw new PhoneParseError("NOT_A_NUMBER");

  // Python validates the region case-sensitively but loads metadata for region.upper().
  const regionValid = typeof defaultCountry === "string" && isSupportedCountry(defaultCountry);
  if (!regionValid && !LEADING_PLUS_CHARS.test(national)) throw new PhoneParseError("INVALID_COUNTRY_CODE");
  const region =
    typeof defaultCountry === "string" && isSupportedCountry(defaultCountry.toUpperCase())
      ? (defaultCountry.toUpperCase() as CountryCode)
      : undefined;

  national = stripExtension(national);
  const plus = LEADING_PLUS_CHARS.exec(national);
  const digits = normalizePhoneDigits(plus ? national.slice(plus[0].length) : national);

  try {
    return parseClean(plus ? `+${digits}` : digits, region);
  } catch (error) {
    if (!(error instanceof ParseError)) throw error;
    if (error.message !== "INVALID_COUNTRY" || !plus || region === undefined) {
      throw new PhoneParseError(error.message);
    }
  }
  // Python retries a "+" number whose country code could not be read as a national number, but
  // only accepts it when the digits themselves carry a country code (an IDD prefix or the default
  // region's own calling code), e.g. "+0031612345678".
  let retried: PhoneNumber;
  try {
    retried = parseClean(digits, region);
  } catch (error) {
    if (error instanceof ParseError) throw new PhoneParseError(error.message);
    throw error;
  }
  const nationalNumber = String(retried.nationalNumber);
  const prefix = digits.endsWith(nationalNumber)
    ? digits.slice(0, digits.length - nationalNumber.length)
    : "";
  const callingCode = String(getCountryCallingCode(region));
  if (!prefix.endsWith(callingCode)) throw new PhoneParseError("INVALID_COUNTRY_CODE");
  return retried;
}
