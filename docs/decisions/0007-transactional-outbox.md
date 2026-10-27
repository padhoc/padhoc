# 0007 — Jobs are queued through a transactional outbox

**Status:** accepted · **Date:** 2026-10-27

## Context

The job queue (procrastinate) lives in the same Postgres database but uses its own
connections. A job deferred while a request's transaction is still open can start before the
rows it needs are committed, and a job deferred after a transaction that then fails leaves a
dangling job.

## Decision

Services never defer jobs. They call `outbox.enqueue(session, task, **kwargs)`, which records
the intent on the session. The API's session dependency, and the worker's `runtime.commit`,
commit the transaction first and then defer everything recorded. Worker tasks that cannot find
their row yet raise and let the retry strategy handle the rare replication lag.

## Consequences

- No job ever observes an uncommitted row; no job survives a rolled-back request.
- Tests run the queue in memory (`InMemoryConnector`) and drain it on demand, which keeps the
  end-to-end tests deterministic.
- A crash between commit and defer loses the job; the retention and polling jobs are periodic
  and the UI shows the stuck status, which is acceptable for now. A relay that scans for
  committed-but-undeferred work is the standard next step if it ever matters.
