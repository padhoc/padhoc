# Key types (v1.0)

Every snapshot has one **key column**. Its type drives normalization, validation, dedupe and
which destinations may receive it. The rules are part of the spec because the membership
index is computed over the normalized value: a consumer who wants to test membership must
normalize exactly the same way.

| Type | `normalization` id | Normalization | Valid when |
| --- | --- | --- | --- |
| `email` | `email-v1` | Trim whitespace, lowercase the whole address | One `@`, non-empty local part, domain with at least one dot, no whitespace, no `..` in the domain |
| `phone` | `phone-e164-v1` | Parse with the source's default country (ISO 3166-1 alpha-2); format as E.164 | libphonenumber considers the number valid |
| `id` | `id-v1` | None (the value is kept verbatim; non-strings are converted with `str()`) | Not null and not whitespace-only |

- Invalid keys are **dropped** from the data files and counted in `rows.invalid`; the report
  lists the reasons (`null`, `empty`, `syntax`, `unparseable`, `invalid`).
- Duplicates (same normalized key) are dropped after the first occurrence in query order
  and counted in `rows.duplicates`. The rule is recorded as `dedupe.rule = "first-row-wins"`.
  Use `ORDER BY` when the choice of surviving row matters.
- Masking for reports: `j***@gmail.com`, `+3161*****89`, `ab***`. Other personal columns are
  masked to their first character plus `***`.

Lowercasing the local part of an e-mail address is technically lossy (RFC 5321 allows
case-sensitive local parts) and deliberately so: every mail provider of consequence treats
them case-insensitively and duplicate detection matters more here.

Test vectors: `fixtures/v1/vectors.json` → `key_normalization`.
