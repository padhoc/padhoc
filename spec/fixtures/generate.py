"""Generate the spec test vectors in spec/fixtures/v1 (deterministic; safe to re-run).

Any implementation of the spec (the Python SDK, the TypeScript SDK, a third-party verifier)
must accept these fixtures and reject the tampered variants. Run from the repo root:

    uv run python spec/fixtures/generate.py
"""

from __future__ import annotations

import hashlib
import hmac
import json
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from sealpod.canonical import canonical_json, fingerprint
from sealpod.keys import KeyType, normalize_key
from sealpod.membership import MembershipIndex, membership_hmac
from sealpod.signing import sign_manifest

OUT = Path(__file__).parent / "v1"
SEED = bytes(range(32))  # fixed private key seed: fixtures are test vectors, not secrets
HMAC_SECRET = hashlib.sha256(b"sealpod-fixture-hmac-secret").digest()


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "data").mkdir(exist_ok=True)

    import pyarrow as pa
    import pyarrow.parquet as pq

    keys = ["ada@example.org", "grace@example.org", "linus@example.org", "ümlaut@example.org"]
    table = pa.table(
        {
            "email": keys,
            "first_name": ["Ada", "Grace", "Linus", "Ümlaut"],
            "country": ["GB", "US", "FI", "DE"],
        }
    )
    part = OUT / "data" / "part-00000.parquet"
    pq.write_table(table, part, compression="zstd")
    part_bytes = part.read_bytes()

    digests = [membership_hmac(HMAC_SECRET, key) for key in keys]
    index = MembershipIndex.build(digests)
    (OUT / "membership.bin").write_bytes(index.to_bytes())

    manifest = {
        "sealpod_manifest_version": "1.0",
        "snapshot_id": "00000000-0000-4000-8000-000000000001",
        "snapshot_number": 1,
        "workspace_id": "00000000-0000-4000-8000-0000000000aa",
        "parent_id": None,
        "derivation": None,
        "created_at": "2026-10-27T10:00:00+00:00",
        "sealed_at": "2026-10-27T10:00:05+00:00",
        "asof": "2026-10-27T10:00:00+00:00",
        "executed_at": "2026-10-27T10:00:01+00:00",
        "source": {
            "id": "00000000-0000-4000-8000-0000000000bb",
            "slug": "demo",
            "type": "postgres",
            "query_language": "sql",
            "adapter_version": "1",
            "template": "fanalists",
        },
        "catalog": {
            "template": "fanalists",
            "version": 1,
            "id": "00000000-0000-4000-8000-0000000000cc",
        },
        "purpose": "marketing",
        "query": {
            "language": "sql",
            "text": "SELECT email, first_name, country FROM marketing_contacts WHERE {{segment:active_fan}}",
            "resolved": "SELECT email, first_name, country FROM sealpod.marketing_contacts WHERE (last_event_at >= CAST('2026-10-27T10:00:00+00:00' AS TIMESTAMPTZ) - INTERVAL '365 DAYS')",
            "sha256": hashlib.sha256(b"resolved").hexdigest(),
            "parameters": {"asof": "2026-10-27T10:00:00+00:00"},
        },
        "key": {
            "column": "email",
            "type": "email",
            "normalization": "email-v1",
            "default_country": None,
        },
        "dedupe": {"rule": "first-row-wins", "on": "normalized_key"},
        "schema": {
            "columns": [
                {"name": "email", "type": "string", "db_type": "text"},
                {"name": "first_name", "type": "string", "db_type": "text"},
                {"name": "country", "type": "string", "db_type": "text"},
            ]
        },
        "rows": {"count": 4, "source_rows": 5, "invalid": 1, "duplicates": 0},
        "files": [
            {
                "path": "data/part-00000.parquet",
                "format": "parquet",
                "sha256": hashlib.sha256(part_bytes).hexdigest(),
                "size": len(part_bytes),
                "rows": 4,
            }
        ],
        "membership_index": {
            "path": "membership.bin",
            "algorithm": "hmac-sha256",
            "entries": len(index),
            "sha256": hashlib.sha256(index.to_bytes()).hexdigest(),
        },
        "retention": {"ttl_days": 7, "expires_at": "2026-11-03T10:00:00+00:00"},
        "warnings": [
            "1 of 5 rows (20.0%) have an invalid key and were dropped — with a non-ASCII dash"
        ],
    }
    private_key = Ed25519PrivateKey.from_private_bytes(SEED)
    signature = sign_manifest(manifest, private_key)
    (OUT / "manifest.json").write_bytes(
        json.dumps(manifest, indent=2, ensure_ascii=False).encode("utf-8")
    )
    (OUT / "signature.json").write_bytes(json.dumps(signature, indent=2).encode("utf-8"))
    (OUT / "canonical.bin").write_bytes(canonical_json(manifest))
    (OUT / "public_key.txt").write_text(signature["public_key"] + "\n")

    tampered = json.loads(json.dumps(manifest))
    tampered["rows"]["count"] = 5
    (OUT / "manifest.tampered.json").write_bytes(
        json.dumps(tampered, indent=2, ensure_ascii=False).encode("utf-8")
    )

    vectors = {
        "canonical_json": [
            {
                "input": {"b": 1, "a": [True, None, "é"], "c": {"z": "x", "y": 2}},
                "canonical": '{"a":[true,null,"é"],"b":1,"c":{"y":2,"z":"x"}}',
            },
            {
                "input": {"s": 'quote" backslash\\ newline\n tab\t'},
                "canonical": '{"s":"quote\\" backslash\\\\ newline\\n tab\\t"}',
            },
        ],
        "fingerprint": {"manifest": "manifest.json", "expected": fingerprint(manifest)},
        "key_normalization": [
            {
                "type": "email",
                "input": "  Ada@Example.ORG ",
                "normalized": "ada@example.org",
                "valid": True,
            },
            {
                "type": "email",
                "input": "not-an-email",
                "normalized": "not-an-email",
                "valid": False,
            },
            {"type": "email", "input": "a@b", "normalized": "a@b", "valid": False},
            {"type": "email", "input": "", "normalized": None, "valid": False},
            {
                "type": "email",
                "input": "two@@example.org",
                "normalized": "two@@example.org",
                "valid": False,
            },
            {
                "type": "email",
                "input": "dots..in@domain..org",
                "normalized": "dots..in@domain..org",
                "valid": False,
            },
            {
                "type": "phone",
                "input": "06 1234 5678",
                "default_country": "NL",
                "normalized": "+31612345678",
                "valid": True,
            },
            {
                "type": "phone",
                "input": "+1 (415) 555-2671",
                "default_country": "NL",
                "normalized": "+14155552671",
                "valid": True,
            },
            {
                "type": "phone",
                "input": "12345",
                "default_country": "NL",
                "normalized": "12345",
                "valid": False,
            },
            {"type": "id", "input": " 42 ", "normalized": " 42 ", "valid": True},
            {"type": "id", "input": "   ", "normalized": None, "valid": False},
        ],
        "membership_hmac": {
            "secret_hex": HMAC_SECRET.hex(),
            "entries": [
                {"key": key, "hmac_hex": membership_hmac(HMAC_SECRET, key).hex()} for key in keys
            ],
            "not_member": {
                "key": "nobody@example.org",
                "hmac_hex": hmac.new(
                    HMAC_SECRET, b"nobody@example.org", hashlib.sha256
                ).hexdigest(),
            },
        },
    }
    for vector in vectors["key_normalization"]:
        result = normalize_key(
            vector["input"], KeyType(vector["type"]), default_country=vector.get("default_country")
        )
        assert result.valid == vector["valid"] and result.value == vector["normalized"], (
            vector,
            result,
        )
    (OUT / "vectors.json").write_bytes(
        json.dumps(vectors, indent=2, ensure_ascii=False).encode("utf-8")
    )
    print(f"wrote fixtures to {OUT}")


if __name__ == "__main__":
    main()
