/** Errors thrown by the SDK. */

/** Base class for all SDK errors. */
export class SealpodError extends Error {
  constructor(message: string, options?: ErrorOptions) {
    super(message, options);
    this.name = "SealpodError";
  }
}

/**
 * A hash, fingerprint or signature did not match, or a snapshot references data it should not.
 * Nothing was returned.
 */
export class VerificationError extends SealpodError {
  constructor(message: string, options?: ErrorOptions) {
    super(message, options);
    this.name = "VerificationError";
  }
}

/**
 * Input is structurally invalid: a manifest misses required fields, a membership index has the
 * wrong length, a manifest contains floats, base64 is malformed. The Python SDK raises
 * `ValueError` in these cases.
 */
export class FormatError extends SealpodError {
  constructor(message: string, options?: ErrorOptions) {
    super(message, options);
    this.name = "FormatError";
  }
}

/** The Sealpod API returned an error response (`{"error": {"code", "message", "details"}}`). */
export class ApiError extends SealpodError {
  readonly status: number;
  readonly code: string;
  readonly details: unknown;

  constructor(status: number, code: string, message: string, details?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }

  override toString(): string {
    return `${this.name}: ${this.status} ${this.code}: ${this.message}`;
  }
}
