# Manifest (v1.0)

`manifest.json` describes one snapshot. It is the object that gets signed and fingerprinted;
everything else in the snapshot is referenced from it by path and SHA-256.

## Fields

| Field | Type | Meaning |
| --- | --- | --- |
| `padhoc_manifest_version` | string | `"1.1"`. Major bumps are incompatible, minor bumps add optional fields. |
| `snapshot_id` | string (UUID) | Globally unique id. |
| `snapshot_number` | integer | Human-friendly number, unique per workspace. |
| `workspace_id` | string (UUID) | Owning workspace; also the key namespace. |
| `parent_id` | string or null | The snapshot this one was derived from or refines. |
| `derivation` | object or null | For system-made children: `{type, reason, request_id, requested_keys}`. `type` is `remove_keys` in v1. |
| `created_at` | RFC 3339 | When the request was accepted. |
| `sealed_at` | RFC 3339 | When the manifest was signed. |
| `asof` | RFC 3339 | Value substituted for `:asof`, `now()`, `CURRENT_DATE` in the query. |
| `executed_at` | RFC 3339 | Start of the read transaction (the point in time the data reflects). |
| `source` | object | `{id, slug, type, query_language, adapter_version, template}` |
| `catalog` | object | `{template, version, id}` of the published catalog the query was validated against. |
| `purpose` | string | Purpose slug the snapshot was made for. |
| `query` | object | `{language, text, resolved, sha256, parameters}`. `text` is what the agent sent; `resolved` is the fully qualified, segment-expanded, parameter-substituted query; `sha256` is over `resolved`. |
| `key` | object | `{column, type, normalization, default_country}`; see [keys.md](keys.md). |
| `dedupe` | object | `{rule: "first-row-wins", on: "normalized_key"}`; for a file of rows `on` is `"row_column"`. |
| `grain` | object, optional (1.1) | Present when one row is a row of a dataset, not a person: `{per: "row", dataset, row_column, columns}`. `columns` are the columns that may leave; the others (the key, the row column) stay in the snapshot. See below. |
| `schema` | object | `{columns: [{name, type, db_type}]}` — `type` is the Arrow type in the Parquet files. |
| `rows` | object | `{count, source_rows, invalid, duplicates}`. `count` is the number of rows in the data files. |
| `files` | array | `[{path, format, sha256, size, rows}]`, relative to the snapshot prefix. |
| `membership_index` | object | `{path, algorithm, entries, sha256}`; `algorithm` is `hmac-sha256`. `entries` is the number of distinct keys: `rows.count` for a list, the people named for a file of rows. |
| `retention` | object | `{ttl_days, expires_at}`. |
| `warnings` | array of strings | Human-readable observations (invalid keys, duplicates, non-deterministic LIMIT…). |

### Files of rows (1.1)

A snapshot without `grain` is a list: one row per person, deduplicated on the normalized key.
A snapshot with `grain.per = "row"` holds one row per row of `grain.dataset`, such as order
lines, deduplicated on `grain.row_column`. A person with many rows has many rows in it, and
a row whose key is empty names nobody. The membership index then holds one entry per person
named, however many rows they have, so `membership_index.entries` can be smaller than
`rows.count`. The data files hold every column of `schema`; a file that leaves holds only
`grain.columns`.

Required fields are marked in [manifest.schema.json](manifest.schema.json). Implementations
must ignore unknown fields (forward compatibility within a major version) and must include
them in the canonical form when present (they are signed like everything else).

## Canonical form

The signature and fingerprint are computed over the **canonical bytes** of the manifest:

1. Object keys sorted by Unicode code point (bytewise on UTF-8).
2. No whitespace: separators are `,` and `:`.
3. UTF-8; non-ASCII characters are emitted as-is (not `\u`-escaped).
4. Strings escape only `"`, `\`, and control characters below U+0020 (`\n`, `\r`, `\t`, `\b`,
   `\f` as short escapes, everything else as `\u00XX`).
5. Numbers are integers only. A manifest never contains floats; a canonicalizer must reject
   them rather than guess a representation.
6. `true`, `false`, `null` as in JSON.

This is the output of Python's `json.dumps(obj, sort_keys=True, separators=(",", ":"),
ensure_ascii=False)` and of JavaScript's `JSON.stringify` on a key-sorted copy. The
fixture `fixtures/v1/canonical.bin` is the canonical form of `fixtures/v1/manifest.json`;
implementations must reproduce it byte for byte.

## Fingerprint

```
fingerprint = "sha256:" + lowercase_hex(SHA-256(canonical_bytes))
```

The fingerprint is what humans approve and what the audit log records. It is also repeated
in `signature.json` so a verifier can check both independently.
