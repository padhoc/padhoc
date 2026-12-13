# Deployment

Padhoc needs Postgres, a master key and one container image. Files go to an S3-compatible
bucket, or for small installs to Postgres itself; the job worker runs as its own process, or
inside the API process. Everything else is optional.

## The image

`ghcr.io/padhoc/padhoc` (or build it: `docker build -t padhoc .`) contains the API, the
built console, the MCP server and the worker.

| Command | Role |
| --- | --- |
| `padhoc-server migrate` | Apply migrations and the job-queue schema (run before each release) |
| `padhoc-server serve [--no-migrate] [--with-worker]` | API on :8000 (or `$PORT`) with console at `/` and MCP at `/mcp`; `--with-worker` also runs the job worker |
| `padhoc-worker [--queues exports,deliveries,notifications,maintenance] [--concurrency N]` | Background work; several instances may share the queue |
| `padhoc-server keygen` | Print a master key |
| `padhoc-server setup-link` | Print a fresh one-time setup link (only while no user exists) |
| `padhoc-server admin create --email … --workspace …` | Create an admin from the command line |
| `padhoc-server copy-files --from postgres --to s3` | Copy every file between the database and a bucket |

## Two shapes

| | One container | API, worker and bucket |
| --- | --- | --- |
| Processes | `padhoc-server serve --with-worker` | `padhoc-server serve` and `padhoc-worker` |
| Files | `PADHOC_STORAGE=postgres` | `PADHOC_STORAGE=s3` and `PADHOC_S3_*` |
| Fits | trying Padhoc, a team with small lists | large lists, many deliveries, more than one API replica |
| Deploy files | `.do/deploy.template.yaml`, `deploy/digitalocean/app.yaml`, `deploy/cloudflare/`, `deploy/docker-compose.one-container.yml` | `deploy/digitalocean/app.production.yaml`, `deploy/docker-compose.yml` |

With files in Postgres the database grows with every snapshot until retention removes the data
(7 days by default), and downloads go through the API instead of the bucket.
[ADR 0014](decisions/0014-one-container-installs.md) explains the trade. To move to a bucket
later: set the `PADHOC_S3_*` variables, run `padhoc-server copy-files --from postgres --to s3`
with them, then set `PADHOC_STORAGE=s3` and restart.

## DigitalOcean App Platform

### One click

[![Deploy to DigitalOcean](https://www.deploytodo.com/do-btn-blue.svg)](https://cloud.digitalocean.com/apps/new?repo=https://github.com/padhoc/padhoc/tree/main)

The button reads `.do/deploy.template.yaml` and creates:

| Component | What | Cost |
| --- | --- | --- |
| `web` | API, console, MCP server and worker in one process, 1 GiB | $10/month |
| `migrate` | a pre-deploy job that applies migrations | per second while it runs |
| `db` | a dev Postgres 17 database that also holds the files | $7/month |

The one value to fill in is `PADHOC_MASTER_KEY` (`openssl rand -base64 32`). When the first
deploy is live, open the `web` component's runtime logs and follow the one-time link to create
the first admin. The button works for public repositories only and builds the `main` branch.

### One command

For a fork, a private repository, or to skip the control panel:

```bash
deploy/digitalocean/deploy.sh --repo <you>/padhoc        # --region, --branch, --name, --dry-run
```

It needs `doctl` (logged in) and access from DigitalOcean to the GitHub repository. It
generates the master key, creates the same app from `deploy/digitalocean/app.yaml` with
deploys on every push, waits for the first deploy and prints the address and the setup link.

### Growing

- **The database**: a dev database has no backups and goes when the app goes. In the app's
  settings, *Convert to a Managed Database* moves the data to a managed cluster.
- **Files in Spaces**: create an access key (`doctl spaces keys create padhoc --grants
  'bucket=;permission=fullaccess'`), set `PADHOC_S3_ENDPOINT=https://ams3.digitaloceanspaces.com`,
  `PADHOC_S3_REGION=ams3`, `PADHOC_S3_BUCKET`, the key pair and `PADHOC_S3_CREATE_BUCKET=true`
  (a key scoped to one bucket needs that bucket to exist instead), copy the files, then switch
  `PADHOC_STORAGE`.
- **A separate worker**: drop `--with-worker` from the `web` run command and add a worker
  component that runs `padhoc-worker --concurrency 2`.

`deploy/digitalocean/app.production.yaml` is that end state: a managed cluster, Spaces and a
separate worker. With a managed cluster, users created in the control panel cannot create tables
by default; as `doadmin` run `GRANT CREATE ON SCHEMA public TO padhoc;`. Connect directly (port
25060) or through a session-mode pool: the job queue uses `LISTEN/NOTIFY`, which
transaction-mode pools break.

### Notes

- `PADHOC_CLIENT_IP_HEADER=do-connecting-ip` makes the audit log record the client's address;
  App Platform puts its own ingress in `X-Forwarded-For`.
- E-mail: outbound SMTP is blocked on many DigitalOcean accounts; `PADHOC_RESEND_API_KEY` goes
  over HTTPS.
- A custom domain: add it to the app and `PADHOC_BASE_URL` follows (`${APP_URL}`). Behind
  Cloudflare's proxy, DigitalOcean asks you not to add the domain to the app; then set
  `PADHOC_BASE_URL` to it yourself.
- Fixed egress IPs for customer firewalls are the paid dedicated egress feature ($25/month).

## Cloudflare

`deploy/cloudflare/` is a Worker in front of one container built from the `Dockerfile`, in the
one-container shape. Cloudflare has no Postgres of its own: bring one with a direct or
session-mode connection (Supabase's session pooler, Neon's direct host, DigitalOcean Managed
Postgres). Import the repository in the dashboard with root directory `deploy/cloudflare`, or
run `npm run deploy` there, then add the secrets `PADHOC_DATABASE_URL` and `PADHOC_MASTER_KEY`.
The first visit starts the container and becomes Padhoc's public address unless
`PADHOC_BASE_URL` is set. A cron trigger restarts the container within a minute when Cloudflare
stops it, and after a deploy or a settings change. Files can move to R2. Containers need a
Workers Paid plan. [deploy/cloudflare/README.md](../deploy/cloudflare/README.md) has the steps.

## Docker Compose

`deploy/docker-compose.yml` is the quickstart: API, worker, Postgres, RustFS (S3 API) and a demo
source. Add `-f deploy/docker-compose.one-container.yml` for the one-container shape. For a small
production setup on one machine, start from it and:

- put a real `PADHOC_MASTER_KEY` and `PADHOC_BASE_URL` (your https URL) in `deploy/.env`;
  Padhoc refuses the quickstart's master key once `PADHOC_BASE_URL` is not localhost, or
  with `PADHOC_ENVIRONMENT=production`;
- put a database password of your own in `deploy/.env` (`PADHOC_POSTGRES_PASSWORD`, letters
  and digits: `openssl rand -hex 24`) before the first `up`: Postgres and Padhoc both read it,
  and the default is in this repository. The `padhoc` role is the database server's superuser.
  Postgres only takes the password when it creates its volume; on an existing install, also run
  `ALTER ROLE padhoc PASSWORD '...'` in the `postgres` service. A source may not use that role
  on that server in any database;
- set `PADHOC_SECURE_COOKIES=true` and terminate TLS in front (Caddy, nginx, Traefik), passing
  `X-Forwarded-For`;
- point `PADHOC_S3_*` at your real bucket and remove the `storage` service, keep RustFS with
  persistent volumes and backups, or keep files in Postgres;
- if you keep RustFS, put a key pair of your own in `deploy/.env` (`PADHOC_S3_ACCESS_KEY`,
  `PADHOC_S3_SECRET_KEY`): RustFS and Padhoc both read it, and the default pair is in this
  repository. The bucket and its console listen on 127.0.0.1 only. When agents or Brevo
  elsewhere must download from the bucket, set `PADHOC_STORAGE_BIND=0.0.0.0` and
  `PADHOC_S3_PUBLIC_ENDPOINT` to its public https address; Padhoc refuses to start with the
  default secret once download links leave the machine. The console stays on 127.0.0.1 (reach
  it over SSH);
- remove the demo SQL mount from the `postgres` service.

## Elsewhere

Any platform that runs a container with environment variables works: Fly.io, Railway, Render,
Kubernetes (a Helm chart is planned), a VM with Compose. `padhoc-server serve` listens on
`$PORT` when the platform sets it. Storage can be Postgres, AWS S3, Cloudflare R2 (EU
jurisdiction available), Hetzner, Scaleway, OVH, MinIO, RustFS or Garage; see
[configuration.md](configuration.md) for the provider notes (checksums, path style, presigned
public endpoint).

## Operating notes

- **Backups:** the Postgres database and the bucket. Without the database the bucket is a pile
  of proofs without context; without the bucket, snapshots cannot be delivered but the audit
  trail and the manifest copies in Postgres survive. With files in Postgres, one backup holds
  both.
- **Logs:** plain lines by default, `PADHOC_LOG_FORMAT=json` for structured. The only link
  ever logged is the first-run setup link; request lines leave out query strings and feed
  secrets.
- **Health:** `/healthz` (process) and `/readyz` (database).
- **Scaling:** the API is stateless; run more replicas behind a load balancer, without
  `--with-worker`. Workers scale horizontally; exports are bounded by the source database and the
  chunked stream, not by worker memory.
- **Cleanup:** the worker runs the retention job every 15 minutes and delivery polling every 5.
  A bucket lifecycle rule on `ws/*/snapshots/*/data/` is a welcome safety net, never the
  mechanism.
