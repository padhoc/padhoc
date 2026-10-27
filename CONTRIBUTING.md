# Contributing to Sealpod

Thanks for looking under the hood. Sealpod is early; the fastest way to help is to run it
against a database of your own and tell us what broke, what confused you, or what was missing.

## Ground rules

- Be kind; see [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).
- Report security issues privately; see [SECURITY.md](SECURITY.md).
- Never put personal data, tokens or login/approval links in issues, tests or fixtures. The
  demo data is generated, keep it that way.
- Contributions to the core are AGPL-3.0, to `spec/` and `sdk/` Apache-2.0. By contributing
  you accept the Contributor License Agreement presented by the CLA bot on your first pull
  request; it allows the maintainer to offer the core under other licenses later.

## Setting up

```bash
make dev install           # Docker services, uv workspace, console, TypeScript SDK
cp .env.example .env       # set SEALPOD_DATABASE_URL to port 5433 and a key from `sealpod-server keygen`
make migrate seed
make api worker console
```

See [docs/development.md](docs/development.md) for a tour of the code.

## Before you open a pull request

```bash
make lint typecheck test   # ruff, biome, mypy, tsc, pytest (needs `make dev`), vitest
```

- Small, focused pull requests merge faster than large ones.
- Add a test for every behaviour change. Database-backed API tests live in `api/tests`,
  pure tests in `core/tests` and `sdk/python/tests`.
- The agent interface is pinned in `api/tests/snapshots/mcp_tools.json`. If you change a
  tool's name, description or schema on purpose, regenerate with `UPDATE_SNAPSHOTS=1 pytest
  api/tests/test_mcp_tools.py` and explain the change in the pull request.
- The snapshot spec (`spec/`) only changes through an ADR in `docs/decisions/`, and the
  fixtures in `spec/fixtures` must be regenerated (`make fixtures`) and pass in both SDKs.
- Add a line to `CHANGELOG.md` under *Unreleased*.
- Conventional commit messages are welcome (`feat:`, `fix:`, `docs:`…) but not enforced.

## Where things go

| Change | Place |
| --- | --- |
| A new destination type | `core/sealpod_core/destinations/`, `services/destinations.py` (config models), `worker/sealpod_worker/delivery.py`, console form |
| A new source adapter | `core/sealpod_core/adapters/` (implement `SourceAdapter`), `services/sources.py` |
| A new notification channel | `core/sealpod_core/notify/`, `worker/sealpod_worker/tasks.py::forward_notification` |
| A new MCP tool | Do not: every tool is a security decision. Open an issue first. |
| A decision with lasting consequences | `docs/decisions/NNNN-title.md` |

## Governance

One maintainer today. Decisions with lasting consequences are recorded as ADRs and discussed
in the open before they land. Releases follow semantic versioning; the spec is versioned
separately (see `spec/versioning.md`). Community support for self-hosting happens in GitHub
issues and discussions; the hosted service has its own support with SLAs.
