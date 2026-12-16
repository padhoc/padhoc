# Architecture decision records

One file per decision, numbered, never edited after acceptance (write a new one that
supersedes it). Format: context, decision, consequences.

| # | Decision | Status |
| --- | --- | --- |
| [0001](0001-sql-not-a-filter-language.md) | SQL with structural boundaries instead of a custom filter language | accepted, superseded in part by 0013 |
| [0002](0002-approval-in-padhoc.md) | Approval always happens in Padhoc, bound to fingerprint and destination | accepted, amended by 0009, 0017 |
| [0003](0003-plain-postgres-and-s3-only.md) | Plain Postgres and an S3 API are the only hard dependencies | accepted, amended by 0014 |
| [0004](0004-membership-index.md) | A per-workspace HMAC membership index outlives the data | accepted |
| [0005](0005-vite-spa-served-by-api.md) | The console is a Vite SPA served by the API container | accepted |
| [0006](0006-licensing.md) | AGPL-3.0 core, Apache-2.0 spec and SDKs, CLA | accepted |
| [0007](0007-transactional-outbox.md) | Jobs are queued through a transactional outbox | accepted |
| [0008](0008-spec-primitives-in-sdk.md) | Spec primitives live in the Apache SDK and the server imports them | accepted |
| [0009](0009-agents-carry-deliveries.md) | Agents carry deliveries; rows never enter the model | accepted |
| [0010](0010-approval-rules.md) | Approval rules decide on the frozen file, with more than purpose and size | accepted |
| [0011](0011-living-lists-and-feeds.md) | Living lists refresh on the agent's call; feeds hand platforms the latest approved file | accepted |
| [0012](0012-lakehouse-sources-through-trino.md) | Lakehouse sources through Trino, with the policy in governed views | accepted |
| [0013](0013-structured-questions-and-lists.md) | Agents ask structured questions and build structured lists; SQL moves to the admin side | accepted |
| [0014](0014-one-container-installs.md) | Small installs run one container and may keep files in Postgres | accepted |
| [0015](0015-questions-count-by-person-column.md) | Questions count people by a person column, and rows where nobody is named; only a list needs the key | accepted |
| [0016](0016-files-of-rows.md) | A file may hold one row per dataset row, and still says whose rows are in it | accepted |
| [0017](0017-approval-keys.md) | A connected app may pass on its people's approvals with a key of its own | accepted |
