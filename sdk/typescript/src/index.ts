/**
 * Padhoc SDK: verify and fetch sealed snapshots.
 *
 * `canonical`, `signing`, `keys` and `membership` are the reference implementation of the open
 * snapshot spec in `spec/`. They have no dependency on the Padhoc server and run in browsers as
 * well as Node. `verifySnapshotDir` and `fetchSnapshot` read and write files and need Node 20+.
 */

export const VERSION = "0.1.0";

export {
  canonicalJson,
  canonicalJsonString,
  compareCodePoints,
  FINGERPRINT_PREFIX,
  fingerprint,
  type JsonValue,
  sha256Hex,
} from "./canonical.js";
export {
  Client,
  type ClientOptions,
  type CreateSnapshotOptions,
  DEFAULT_TIMEOUT_MS,
  type DeliverSnapshotOptions,
  type FetchedSnapshot,
  type FetchSnapshotOptions,
  fetchSnapshot,
  type Grant,
  type GrantFile,
  type JsonObject,
  type QueryParams,
  USER_AGENT,
} from "./client.js";
export {
  base64Decode,
  base64Encode,
  bytesEqual,
  compareBytes,
  hexDecode,
  hexEncode,
  utf8Decode,
  utf8Encode,
} from "./encoding.js";
export { ApiError, FormatError, PadhocError, VerificationError } from "./errors.js";
export {
  KeyType,
  maskKey,
  maskValue,
  NORMALIZATION_VERSION,
  type NormalizationFailure,
  type NormalizedKey,
  type NormalizeKeyOptions,
  normalizeEmail,
  normalizeId,
  normalizeKey,
  normalizePhone,
  pyStrip,
} from "./keys.js";
export {
  MANIFEST_VERSION,
  type Manifest,
  type ManifestFile,
  type ManifestGrain,
  type ManifestMembershipIndex,
  REQUIRED_FILE_FIELDS,
  REQUIRED_MEMBERSHIP_FIELDS,
  REQUIRED_TOP_LEVEL,
  validateManifestShape,
} from "./manifest.js";
export { type McpServerConfig, mcpServerConfig } from "./mcp.js";
export {
  ALGORITHM as MEMBERSHIP_ALGORITHM,
  ENTRY_SIZE as MEMBERSHIP_ENTRY_SIZE,
  type MembershipDiff,
  MembershipIndex,
  membershipHmac,
} from "./membership.js";
export { PhoneParseError, parsePhoneLikePython } from "./phone.js";
export {
  ALGORITHM as SIGNATURE_ALGORITHM,
  decodePublicKey,
  encodePublicKey,
  keyIdFor,
  publicKeyFromPrivate,
  SIGNATURE_VERSION,
  type SignatureDocument,
  signManifest,
  type VerifySignatureOptions,
  verifySignature,
} from "./signing.js";
export {
  MANIFEST_FILE,
  SIGNATURE_FILE,
  type VerificationResult,
  type VerifySnapshotOptions,
  verifySnapshotDir,
} from "./verify.js";
