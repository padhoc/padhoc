import { describe, expect, it } from "vitest";
import { FormatError, hexDecode, hexEncode, MembershipIndex, membershipHmac } from "../src/index.js";
import { readFixture, readVectors } from "./fixtures.js";

const vectors = readVectors().membership_hmac;
const secret = hexDecode(vectors.secret_hex);
const bin = readFixture("membership.bin");

describe("membershipHmac", () => {
  it("matches every vector (including a non-ASCII key)", () => {
    for (const entry of vectors.entries) {
      expect(hexEncode(membershipHmac(secret, entry.key))).toBe(entry.hmac_hex);
    }
    expect(hexEncode(membershipHmac(secret, vectors.not_member.key))).toBe(vectors.not_member.hmac_hex);
  });
});

describe("MembershipIndex", () => {
  const index = MembershipIndex.fromBytes(bin);

  it("parses membership.bin", () => {
    expect(index.size).toBe(4);
    expect(index.toBytes()).toEqual(bin);
    expect([...index].map(hexEncode)).toEqual(
      vectors.entries.map((entry) => entry.hmac_hex).sort((a, b) => a.localeCompare(b)),
    );
  });

  it("finds members by digest and by key", () => {
    for (const entry of vectors.entries) {
      expect(index.contains(hexDecode(entry.hmac_hex))).toBe(true);
      expect(index.containsKey(secret, entry.key)).toBe(true);
    }
  });

  it("rejects non-members and wrong-sized digests", () => {
    expect(index.contains(hexDecode(vectors.not_member.hmac_hex))).toBe(false);
    expect(index.containsKey(secret, vectors.not_member.key)).toBe(false);
    expect(index.containsKey(new Uint8Array(32), "ada@example.org")).toBe(false);
    expect(index.contains(new Uint8Array(31))).toBe(false);
    expect(index.contains(new Uint8Array(0))).toBe(false);
  });

  it("builds a sorted, de-duplicated index from digests in any order", () => {
    const digests = vectors.entries.map((entry) => hexDecode(entry.hmac_hex)).reverse();
    const built = MembershipIndex.build([...digests, ...digests]);
    expect(built.toBytes()).toEqual(bin);
    expect(MembershipIndex.build([]).size).toBe(0);
    expect(() => MembershipIndex.build([new Uint8Array(16)])).toThrow(FormatError);
  });

  it("validates length and order", () => {
    expect(() => MembershipIndex.fromBytes(bin.subarray(0, 40))).toThrow(/multiple of 32/);
    const unsorted = new Uint8Array(bin);
    unsorted.set(bin.subarray(32, 64), 0);
    unsorted.set(bin.subarray(0, 32), 32);
    expect(() => MembershipIndex.fromBytes(unsorted)).toThrow(/not sorted and unique/);
    const duplicated = new Uint8Array(bin);
    duplicated.set(bin.subarray(0, 32), 32);
    expect(() => MembershipIndex.fromBytes(duplicated)).toThrow(FormatError);
    expect(MembershipIndex.fromBytes(new Uint8Array(0)).size).toBe(0);
  });

  it("diffs against a parent index", () => {
    const [a, b] = vectors.entries.map((entry) => hexDecode(entry.hmac_hex));
    const parent = MembershipIndex.build([
      a as Uint8Array,
      b as Uint8Array,
      hexDecode(vectors.not_member.hmac_hex),
    ]);
    expect(index.diff(parent)).toEqual({ added: 2, removed: 1 });
    expect(parent.diff(index)).toEqual({ added: 1, removed: 2 });
    expect(index.diff(index)).toEqual({ added: 0, removed: 0 });
    expect(index.diff(MembershipIndex.build([]))).toEqual({ added: 4, removed: 0 });
  });

  it("exposes entries by position", () => {
    expect(hexEncode(index.at(0))).toBe("137a44f09389ca09ffc2da9ce066d141e76a0ee055faf57fadcf4f7cc65006ea");
    expect(() => index.at(4)).toThrow(RangeError);
  });
});
