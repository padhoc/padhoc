/**
 * Membership index (spec/membership-index.md).
 *
 * `membership.bin` is the concatenation of the sorted, de-duplicated HMAC-SHA256 digests of every
 * normalized key in the snapshot. 32 bytes per entry, no header. Because the HMAC key is a
 * per-workspace secret, the file reveals nothing on its own, yet the workspace can answer "was
 * this key in snapshot N?" long after the Parquet files are gone.
 */

import { hmac } from "@noble/hashes/hmac.js";
import { sha256 } from "@noble/hashes/sha2.js";
import { compareBytes, utf8Encode } from "./encoding.js";
import { FormatError } from "./errors.js";

export const ENTRY_SIZE = 32;
export const ALGORITHM = "hmac-sha256";

export function membershipHmac(secret: Uint8Array, normalizedKey: string): Uint8Array {
  return hmac(sha256, secret, utf8Encode(normalizedKey));
}

export interface MembershipDiff {
  /** Entries present in this index but not in the other (the parent). */
  added: number;
  /** Entries present in the other index but not in this one. */
  removed: number;
}

/** An in-memory, sorted list of 32-byte digests with binary search. */
export class MembershipIndex {
  private readonly data: Uint8Array;

  private constructor(data: Uint8Array) {
    this.data = data;
  }

  /** Build an index from digests in any order; duplicates are dropped. */
  static build(digests: Iterable<Uint8Array>): MembershipIndex {
    const entries: Uint8Array[] = [];
    for (const digest of digests) {
      if (digest.length !== ENTRY_SIZE) {
        throw new FormatError(`membership digests must be ${ENTRY_SIZE} bytes`);
      }
      entries.push(digest);
    }
    entries.sort(compareBytes);
    const unique: Uint8Array[] = [];
    for (const entry of entries) {
      const last = unique[unique.length - 1];
      if (last === undefined || compareBytes(last, entry) !== 0) unique.push(entry);
    }
    const data = new Uint8Array(unique.length * ENTRY_SIZE);
    for (let i = 0; i < unique.length; i++) {
      data.set(unique[i] as Uint8Array, i * ENTRY_SIZE);
    }
    return new MembershipIndex(data);
  }

  /** Parse the bytes of `membership.bin`; validates length and sorted-unique order. */
  static fromBytes(data: Uint8Array): MembershipIndex {
    if (data.length % ENTRY_SIZE !== 0) {
      throw new FormatError("membership index length is not a multiple of 32 bytes");
    }
    const copy = new Uint8Array(data);
    const count = copy.length / ENTRY_SIZE;
    for (let i = 1; i < count; i++) {
      const prev = copy.subarray((i - 1) * ENTRY_SIZE, i * ENTRY_SIZE);
      const cur = copy.subarray(i * ENTRY_SIZE, (i + 1) * ENTRY_SIZE);
      if (compareBytes(prev, cur) >= 0) {
        throw new FormatError("membership index is not sorted and unique");
      }
    }
    return new MembershipIndex(copy);
  }

  toBytes(): Uint8Array {
    return new Uint8Array(this.data);
  }

  get size(): number {
    return this.data.length / ENTRY_SIZE;
  }

  /** The i-th digest (a copy). */
  at(index: number): Uint8Array {
    if (!Number.isInteger(index) || index < 0 || index >= this.size) {
      throw new RangeError(`index ${index} out of range`);
    }
    return this.data.slice(index * ENTRY_SIZE, (index + 1) * ENTRY_SIZE);
  }

  *[Symbol.iterator](): IterableIterator<Uint8Array> {
    for (let i = 0; i < this.size; i++) yield this.at(i);
  }

  private entry(index: number): Uint8Array {
    return this.data.subarray(index * ENTRY_SIZE, (index + 1) * ENTRY_SIZE);
  }

  contains(digest: Uint8Array): boolean {
    if (!(digest instanceof Uint8Array) || digest.length !== ENTRY_SIZE) return false;
    let lo = 0;
    let hi = this.size;
    while (lo < hi) {
      const mid = (lo + hi) >>> 1;
      const cmp = compareBytes(this.entry(mid), digest);
      if (cmp === 0) return true;
      if (cmp < 0) lo = mid + 1;
      else hi = mid;
    }
    return false;
  }

  containsKey(secret: Uint8Array, normalizedKey: string): boolean {
    return this.contains(membershipHmac(secret, normalizedKey));
  }

  /** Count entries added and removed in this index relative to `other` (the parent). */
  diff(other: MembershipIndex): MembershipDiff {
    let i = 0;
    let j = 0;
    let added = 0;
    let removed = 0;
    const n = this.size;
    const m = other.size;
    while (i < n && j < m) {
      const cmp = compareBytes(this.entry(i), other.entry(j));
      if (cmp === 0) {
        i++;
        j++;
      } else if (cmp < 0) {
        added++;
        i++;
      } else {
        removed++;
        j++;
      }
    }
    added += n - i;
    removed += m - j;
    return { added, removed };
  }
}
