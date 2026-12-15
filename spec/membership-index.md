# Membership index (v1.0)

`membership.bin` answers "was this key in this snapshot?" after the data itself is gone, and
makes it possible to compare two snapshots without reading either.

## Format

- A sequence of **32-byte** entries, no header, no separators.
- Each entry is `HMAC-SHA256(secret, UTF-8(normalized_key))` where `secret` is the
  workspace's membership key and `normalized_key` follows [keys.md](keys.md).
- Entries are **sorted ascending** (bytewise) and **unique**. A file whose length is not a
  multiple of 32, or whose entries are not strictly increasing, is invalid.
- The manifest records `membership_index.entries` (which equals `rows.count` for a list, and
  the number of people named for a file of rows, see [manifest.md](manifest.md)) and the
  SHA-256 of the file.

## Properties

- **No readable personal data.** Without the workspace secret the file is noise. Destroying
  the secret ("crypto-shredding", done when a workspace is deleted) makes every index of that
  workspace meaningless at once.
- **Lookup** is a binary search: `O(log n)`.
- **Diff** of two indexes of the same workspace is a linear merge: the number of entries only
  in A (`added`) and only in B (`removed`). Padhoc reports this for a child relative to its
  parent, and can compute it for any pair.
- **Deletion requests** search the HMAC of the requested key across all indexes of a
  workspace. The server derives children without the key for active, undelivered snapshots
  and logs delivered ones; see docs/threat-model.md for the legal note on retaining an entry.

## What it is not

The HMAC is a pseudonym, not anonymisation: with the secret, membership can be tested.
Retaining the index is justified by accountability (who was on the list that was approved),
not by consent. Treat the file as personal data under the GDPR.
