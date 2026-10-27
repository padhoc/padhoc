# Security policy

Sealpod exists to keep personal data out of places it should not be. A vulnerability in it is
not a formality; please report it, and please report it privately.

## Reporting a vulnerability

- Preferred: a [private security advisory on GitHub](https://github.com/sealpod/sealpod/security/advisories/new).
- Alternative: security@sealpod.dev. Ask for a PGP key in a first message if you need one.
- Do **not** open a public issue for anything that could let someone read data, bypass an
  approval, forge a signature or escalate a token.

Include what you found, how to reproduce it, which version or commit, and what impact you
think it has. You will get an acknowledgement within 3 working days and a status update at
least every 7 days until it is resolved. We credit reporters in the release notes unless you
prefer otherwise. We do not pay bounties at this stage.

## Supported versions

Pre-1.0: the latest release and `main`. Fixes are not backported.

## What we consider in scope

- Reading rows, files or credentials through the API or MCP server without the right token or
  role.
- Delivering a snapshot without a valid approval for that fingerprint and destination, or
  changing what an approval covers.
- Forging or altering manifests, signatures or membership indexes undetected.
- Breaking the SQL validator (reaching tables outside the catalog, non-determinism, data
  exfiltration via functions).
- Information leaks in reports below the k-anonymity threshold.
- Secrets in logs. The only link that is ever logged is the one-time setup link.

## Hardening checklist for operators

- Run the source connection as a dedicated read-only role on a schema of views.
- Keep `SEALPOD_MASTER_KEY` in a secret store, never in the database or in git.
- Set `SEALPOD_SECURE_COOKIES=true` and serve over HTTPS; put the API behind a reverse proxy
  that sets `X-Forwarded-For`.
- Pin the workspace public key in consumers (`sealpod fetch --public-key`).
- Keep retention short; the default is 7 days.
- Review the audit log; everything a token or user does is in it.

See [docs/threat-model.md](docs/threat-model.md) for the model behind these choices.
