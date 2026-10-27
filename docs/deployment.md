# Deployment

Sealpod needs plain Postgres, any S3-compatible bucket, one container image and two processes.
Everything else is optional.

## The image

`ghcr.io/sealpod/sealpod` (or build it: `docker build -t sealpod .`) contains the API, the
built console, the MCP server and the worker.

| Command | Role |
| --- | --- |
| `sealpod-server migrate` | Apply migrations and the job-queue schema (run before each release) |
| `sealpod-server serve [--no-migrate]` | API on :8000 with console at `/` and MCP at `/mcp` |
| `sealpod-worker [--queues exports,deliveries,notifications,maintenance] [--concurrency N]` | Background work; several instances may share the queue |
| `sealpod-server keygen` | Print a master key |
| `sealpod-server setup-link` | Print a fresh one-time setup link (only while no user exists) |
| `sealpod-server admin create --email … --workspace …` | Create an admin from the command line |

## Docker Compose

`deploy/docker-compose.yml` is the quickstart: API, worker, Postgres, RustFS (S3 API) and a demo
source. For a small production setup on one machine, start from it and:

- put a real `SEALPOD_MASTER_KEY` and `SEALPOD_BASE_URL` (your https URL) in `deploy/.env`;
- set `SEALPOD_SECURE_COOKIES=true` and terminate TLS in front (Caddy, nginx, Traefik), passing
  `X-Forwarded-For`;
- point `SEALPOD_S3_*` at your real bucket and remove the `storage` service, or keep RustFS
  with persistent volumes and backups;
- remove the demo SQL mount from the `postgres` service.

## DigitalOcean App Platform

`deploy/digitalocean/app.yaml` describes the app: a web service (API + console + MCP), a worker
component, and a pre-deploy migration job, all from the same Dockerfile. Prepare:

1. **Managed Postgres.** Create a database user for Sealpod. Users created in the control panel
   cannot create tables by default; as `doadmin` run:
   ```sql
   GRANT CREATE ON SCHEMA public TO sealpod;
   -- or give Sealpod its own schema and set it in the URL:
   -- CREATE SCHEMA sealpod AUTHORIZATION sealpod;  then  ...?options=-csearch_path%3Dsealpod
   ```
   Connect directly (port 25060) or through a session-mode pooler. The job queue uses
   `LISTEN/NOTIFY`, which transaction-mode poolers break.
2. **Spaces.** A private bucket in `ams3` (EU) and an access key scoped to that bucket with
   read/write. Set `SEALPOD_S3_ENDPOINT=https://ams3.digitaloceanspaces.com`,
   `SEALPOD_S3_REGION=ams3`, `SEALPOD_S3_PATH_STYLE=false`.
3. **Secrets.** `SEALPOD_MASTER_KEY`, the Spaces key pair and, for e-mail, a Resend API key
   (outbound SMTP is blocked on many DigitalOcean accounts; the Resend API goes over HTTPS).
4. **Fixed egress IPs** for customer firewalls are the paid "dedicated egress" feature.
5. `doctl apps create --spec deploy/digitalocean/app.yaml`, then read the setup link from the
   `api` component's runtime logs.

## Elsewhere

Any platform that runs a container with environment variables works: Fly.io, Railway, Render,
Kubernetes (a Helm chart is planned), a VM with Compose. Storage can be AWS S3, Cloudflare R2
(EU jurisdiction available), Hetzner, Scaleway, OVH, MinIO, RustFS or Garage; see
[configuration.md](configuration.md) for the provider notes (checksums, path style, presigned
public endpoint).

## Operating notes

- **Backups:** the Postgres database and the bucket. Without the database the bucket is a pile
  of proofs without context; without the bucket, snapshots cannot be delivered but the audit
  trail and the manifest copies in Postgres survive.
- **Logs:** plain lines by default, `SEALPOD_LOG_FORMAT=json` for structured. The only link
  ever logged is the first-run setup link.
- **Health:** `/healthz` (process) and `/readyz` (database).
- **Scaling:** the API is stateless; run more replicas behind a load balancer. Workers scale
  horizontally; exports are bounded by the source database and the chunked stream, not by
  worker memory.
- **Cleanup:** the worker runs the retention job every 15 minutes and delivery polling every 5.
  A bucket lifecycle rule on `ws/*/snapshots/*/data/` is a welcome safety net, never the
  mechanism.
