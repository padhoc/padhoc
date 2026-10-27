# Signature (v1.0)

`signature.json` proves that a specific workspace sealed a specific manifest.

```json
{
  "sealpod_signature_version": "1.0",
  "algorithm": "ed25519",
  "key_id": "5b1e8d0b3c2a9f10",
  "public_key": "<base64 of the raw 32-byte Ed25519 public key>",
  "fingerprint": "sha256:<hex>",
  "signature": "<base64 of the 64-byte Ed25519 signature>"
}
```

- The message that is signed is the **canonical manifest bytes** ([manifest.md](manifest.md)),
  not the fingerprint. Signing the bytes and publishing the hash gives verifiers two
  independent checks.
- `key_id` is the first 16 hex characters of `SHA-256(raw public key)`; a label, not a secret.
- Each workspace has exactly one signing key pair in v1. The private key is encrypted at rest
  with the installation's master key and never leaves the server. Key rotation is a v1.x
  addition: a rotated workspace publishes several public keys and `key_id` selects one.

## Verification

```
1. algorithm == "ed25519"                                  else reject
2. if a pinned public key is supplied: it == public_key    else reject
3. fingerprint == "sha256:" + hex(sha256(canonical(manifest)))   else reject
4. Ed25519.verify(public_key, signature, canonical(manifest))    else reject
```

Pin the public key whenever origin matters: a verifier that trusts the embedded key proves
that the manifest is intact, not who sealed it. The key is published at
`GET /api/v1/workspaces/{workspace_id}/public-key` and shown in the console.

Reject means: stop, deliver nothing, log the failure. The reference SDKs raise
`VerificationError` and return no data.
