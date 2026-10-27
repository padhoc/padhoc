import { readFileSync } from "node:fs";
import { copyFile, readFile, rm, writeFile } from "node:fs/promises";
import path from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import { type Manifest, signManifest, VerificationError, verifySnapshotDir } from "../src/index.js";
import { safeJoin, sha256File } from "../src/node.js";
import {
  copyFixtureDir,
  FIXTURE_SEED,
  FIXTURES,
  fixturePath,
  readJsonFixture,
  removeDir,
} from "./fixtures.js";

const publicKey = readFileSync(fixturePath("public_key.txt"), "utf8").trim();
const expectedFingerprint = readJsonFixture<{ fingerprint: string }>("signature.json").fingerprint;

/** Write a modified manifest into `dir` and re-sign it with the fixture key. */
async function resign(dir: string, mutate: (manifest: Manifest) => void): Promise<void> {
  const manifest = readJsonFixture<Manifest>("manifest.json");
  mutate(manifest);
  await writeFile(path.join(dir, "manifest.json"), JSON.stringify(manifest, null, 2));
  await writeFile(
    path.join(dir, "signature.json"),
    JSON.stringify(signManifest(manifest, FIXTURE_SEED), null, 2),
  );
}

describe("verifySnapshotDir", () => {
  let dir: string | undefined;

  afterEach(async () => {
    await removeDir(dir);
    dir = undefined;
  });

  it("accepts the fixture directory", async () => {
    const result = await verifySnapshotDir(FIXTURES);
    expect(result).toMatchObject({
      ok: true,
      fingerprint: expectedFingerprint,
      snapshotId: "00000000-0000-4000-8000-000000000001",
      rows: 4,
      filesChecked: ["data/part-00000.parquet"],
      membershipChecked: true,
    });
    expect(result.manifest.files).toHaveLength(1);
  });

  it("accepts the fixture directory with the workspace key pinned", async () => {
    const result = await verifySnapshotDir(FIXTURES, { publicKey });
    expect(result.ok).toBe(true);
  });

  it("rejects a wrong pinned key", async () => {
    await expect(verifySnapshotDir(FIXTURES, { publicKey: `B${publicKey.slice(1)}` })).rejects.toThrow(
      /pinned/,
    );
  });

  it("rejects a modified parquet byte", async () => {
    dir = await copyFixtureDir();
    const part = path.join(dir, "data", "part-00000.parquet");
    const bytes = new Uint8Array(await readFile(part));
    bytes[100] = (bytes[100] ?? 0) ^ 0xff;
    await writeFile(part, bytes);
    await expect(verifySnapshotDir(dir)).rejects.toThrow(VerificationError);
    await expect(verifySnapshotDir(dir)).rejects.toThrow(/hash mismatch for data\/part-00000.parquet/);
  });

  it("rejects a truncated parquet file by size before hashing", async () => {
    dir = await copyFixtureDir();
    const part = path.join(dir, "data", "part-00000.parquet");
    await writeFile(part, (await readFile(part)).subarray(0, 1000));
    await expect(verifySnapshotDir(dir)).rejects.toThrow(/size mismatch/);
  });

  it("requires data files unless requireData is false", async () => {
    dir = await copyFixtureDir();
    await rm(path.join(dir, "data", "part-00000.parquet"));
    await expect(verifySnapshotDir(dir)).rejects.toThrow(/missing data file data\/part-00000.parquet/);
    const result = await verifySnapshotDir(dir, { requireData: false, publicKey });
    expect(result).toMatchObject({ ok: true, filesChecked: [], membershipChecked: true, rows: 4 });
  });

  it("tolerates a missing membership index only when requireData is false", async () => {
    dir = await copyFixtureDir();
    await rm(path.join(dir, "membership.bin"));
    await expect(verifySnapshotDir(dir)).rejects.toThrow(/missing membership index/);
    const result = await verifySnapshotDir(dir, { requireData: false });
    expect(result).toMatchObject({ filesChecked: ["data/part-00000.parquet"], membershipChecked: false });
  });

  it("rejects a tampered manifest", async () => {
    dir = await copyFixtureDir();
    await copyFile(fixturePath("manifest.tampered.json"), path.join(dir, "manifest.json"));
    await expect(verifySnapshotDir(dir)).rejects.toThrow(/fingerprint mismatch/);
  });

  it("rejects a membership index whose size does not match the entry count", async () => {
    dir = await copyFixtureDir();
    await resign(dir, (manifest) => {
      manifest.membership_index.entries = 5;
    });
    await expect(verifySnapshotDir(dir)).rejects.toThrow(/membership index size does not match/);
  });

  it("rejects a corrupted membership index", async () => {
    dir = await copyFixtureDir();
    const index = path.join(dir, "membership.bin");
    const bytes = new Uint8Array(await readFile(index));
    bytes[0] = (bytes[0] ?? 0) ^ 0x01;
    await writeFile(index, bytes);
    await expect(verifySnapshotDir(dir)).rejects.toThrow(/hash mismatch for membership index/);
  });

  it("refuses paths that escape the snapshot directory", async () => {
    dir = await copyFixtureDir();
    await resign(dir, (manifest) => {
      const first = manifest.files[0];
      if (first) first.path = "../escape.parquet";
    });
    await expect(verifySnapshotDir(dir)).rejects.toThrow(/outside the snapshot/);
    await resign(dir, (manifest) => {
      manifest.membership_index.path = "/etc/passwd";
    });
    await expect(verifySnapshotDir(dir)).rejects.toThrow(/outside the snapshot/);
  });

  it("rejects a manifest with missing fields", async () => {
    dir = await copyFixtureDir();
    await resign(dir, (manifest) => {
      delete (manifest as Record<string, unknown>).retention;
    });
    await expect(verifySnapshotDir(dir)).rejects.toThrow(VerificationError);
    await expect(verifySnapshotDir(dir)).rejects.toThrow(/missing fields: retention/);
  });

  it("requires manifest.json and signature.json", async () => {
    dir = await copyFixtureDir();
    await rm(path.join(dir, "signature.json"));
    await expect(verifySnapshotDir(dir)).rejects.toThrow(/signature.json are required/);
  });
});

describe("node helpers", () => {
  it("hashes files in chunks", async () => {
    expect(await sha256File(fixturePath("membership.bin"))).toBe(
      "624ddb0489318b4ba2a7e4e97b92302f5d748856fd78cfcb760839f16ac6faee",
    );
  });

  it("joins paths safely", async () => {
    expect(await safeJoin(FIXTURES, "data/part-00000.parquet")).toBe(
      path.join(FIXTURES, "data", "part-00000.parquet"),
    );
    await expect(safeJoin(FIXTURES, "../v1-other")).rejects.toThrow(VerificationError);
    await expect(safeJoin(FIXTURES, "..")).rejects.toThrow(VerificationError);
    await expect(safeJoin(FIXTURES, "/tmp")).rejects.toThrow(VerificationError);
  });
});
