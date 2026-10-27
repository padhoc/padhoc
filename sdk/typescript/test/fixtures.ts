/** Access to the cross-language fixtures in spec/fixtures/v1 (used directly, never copied into the package). */

import { readFileSync } from "node:fs";
import { cp, mkdtemp, rm } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

export const FIXTURES = path.resolve(
  path.dirname(fileURLToPath(import.meta.url)),
  "../../../spec/fixtures/v1",
);

/** The fixtures were signed with this private key seed (`bytes(range(32))` in generate.py). */
export const FIXTURE_SEED = Uint8Array.from({ length: 32 }, (_, i) => i);

export interface Vectors {
  canonical_json: { input: unknown; canonical: string }[];
  fingerprint: { manifest: string; expected: string };
  key_normalization: {
    type: string;
    input: string;
    default_country?: string;
    normalized: string | null;
    valid: boolean;
  }[];
  membership_hmac: {
    secret_hex: string;
    entries: { key: string; hmac_hex: string }[];
    not_member: { key: string; hmac_hex: string };
  };
}

export function fixturePath(name: string): string {
  return path.join(FIXTURES, name);
}

export function readFixture(name: string): Uint8Array {
  return new Uint8Array(readFileSync(fixturePath(name)));
}

export function readJsonFixture<T = unknown>(name: string): T {
  return JSON.parse(readFileSync(fixturePath(name), "utf8")) as T;
}

export function readVectors(): Vectors {
  return readJsonFixture<Vectors>("vectors.json");
}

/** Copy the fixture directory into a fresh temp dir so tests can tamper with it. */
export async function copyFixtureDir(): Promise<string> {
  const dir = await mkdtemp(path.join(os.tmpdir(), "sealpod-sdk-"));
  await cp(FIXTURES, dir, { recursive: true });
  return dir;
}

export async function makeTempDir(): Promise<string> {
  return mkdtemp(path.join(os.tmpdir(), "sealpod-sdk-"));
}

export async function removeDir(dir: string | undefined): Promise<void> {
  if (dir) await rm(dir, { recursive: true, force: true });
}
