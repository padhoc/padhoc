# padhoc (Python SDK)

Fetch and verify [Padhoc](https://github.com/padhoc/padhoc) snapshots, and the
reference implementation of the snapshot spec primitives (canonical JSON, fingerprint,
Ed25519 signature, key normalization, membership index).

Licensed under Apache-2.0 so any consumer can verify snapshots without depending on the
AGPL server.

```bash
pip install "padhoc[all]"
```

## Verify a snapshot offline

```bash
padhoc verify ./snapshot-dir --public-key <base64 workspace key>
```

```python
from padhoc import verify_snapshot_dir

result = verify_snapshot_dir("./snapshot-dir", public_key="…")
print(result.ok, result.fingerprint, result.rows)
```

## Fetch through a grant (service token)

```python
from padhoc import Client

client = Client("https://padhoc.example.com", token="ph_service_…")
snapshot = client.fetch_snapshot("5b1e…", dest="./out")  # downloads, verifies hashes + signature
table = snapshot.to_arrow()  # needs pyarrow
```

Every download is checked against the signed manifest. A mismatch raises
`padhoc.VerificationError` and nothing is returned.
