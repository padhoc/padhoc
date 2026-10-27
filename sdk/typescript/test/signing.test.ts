import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import {
  base64Decode,
  base64Encode,
  decodePublicKey,
  keyIdFor,
  publicKeyFromPrivate,
  type SignatureDocument,
  signManifest,
  VerificationError,
  verifySignature,
} from "../src/index.js";
import { FIXTURE_SEED, fixturePath, readJsonFixture, readVectors } from "./fixtures.js";

const manifest = readJsonFixture("manifest.json");
const tampered = readJsonFixture("manifest.tampered.json");
const signature = readJsonFixture<SignatureDocument>("signature.json");
const publicKey = readFileSync(fixturePath("public_key.txt"), "utf8").trim();
const vectors = readVectors();

describe("verifySignature", () => {
  it("accepts the fixture and returns the fingerprint", () => {
    expect(verifySignature(manifest, signature)).toBe(vectors.fingerprint.expected);
  });

  it("accepts the fixture with the workspace key pinned", () => {
    expect(verifySignature(manifest, signature, { publicKey })).toBe(signature.fingerprint);
    expect(publicKey).toBe(signature.public_key);
  });

  it("rejects the tampered manifest", () => {
    expect(() => verifySignature(tampered, signature)).toThrow(VerificationError);
    expect(() => verifySignature(tampered, signature)).toThrow(/fingerprint mismatch/);
  });

  it("rejects a wrong pinned key", () => {
    const other = base64Encode(publicKeyFromPrivate(Uint8Array.from({ length: 32 }, () => 7)));
    expect(() => verifySignature(manifest, signature, { publicKey: other })).toThrow(VerificationError);
    expect(() => verifySignature(manifest, signature, { publicKey: other })).toThrow(/pinned/);
  });

  it("rejects a corrupted signature", () => {
    const raw = base64Decode(signature.signature);
    raw[10] = (raw[10] ?? 0) ^ 0x01;
    const corrupted = { ...signature, signature: base64Encode(raw) };
    expect(() => verifySignature(manifest, corrupted)).toThrow(VerificationError);
    expect(() => verifySignature(manifest, corrupted)).toThrow(/signature is invalid/);
  });

  it("rejects a signature made with another key but a matching fingerprint", () => {
    const otherSeed = Uint8Array.from({ length: 32 }, (_, i) => 255 - i);
    const other = signManifest(manifest, otherSeed);
    const forged = { ...signature, signature: other.signature };
    expect(() => verifySignature(manifest, forged)).toThrow(/signature is invalid/);
  });

  it("rejects malformed documents", () => {
    expect(() => verifySignature(manifest, { ...signature, signature: "not base64!" })).toThrow(
      VerificationError,
    );
    expect(() => verifySignature(manifest, { ...signature, signature: "AAAA" })).toThrow(
      /signature is invalid/,
    );
    expect(() => verifySignature(manifest, { ...signature, algorithm: "rsa" })).toThrow(
      /unsupported signature algorithm/,
    );
    expect(() => verifySignature(manifest, { ...signature, public_key: undefined })).toThrow(/no public key/);
    expect(() => verifySignature(manifest, { ...signature, public_key: "AAAA" })).toThrow(
      /invalid public key/,
    );
    expect(() => verifySignature(manifest, null)).toThrow(VerificationError);
    expect(() => verifySignature(manifest, [])).toThrow(VerificationError);
  });
});

describe("keys and signing", () => {
  it("derives the fixture key id", () => {
    expect(keyIdFor(decodePublicKey(publicKey))).toBe(signature.key_id);
    expect(signature.key_id).toBe("56475aa75463474c");
  });

  it("reproduces signature.json exactly from the fixture seed (Ed25519 is deterministic)", () => {
    expect(signManifest(manifest, FIXTURE_SEED)).toEqual(signature);
  });

  it("round-trips public keys through base64", () => {
    const raw = decodePublicKey(publicKey);
    expect(raw).toHaveLength(32);
    expect(base64Encode(raw)).toBe(publicKey);
    expect(() => decodePublicKey("QQ==")).toThrow(/expected 32 bytes/);
    expect(() => decodePublicKey("***")).toThrow(VerificationError);
  });
});
