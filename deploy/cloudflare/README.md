# Padhoc on Cloudflare

A Worker in front of one [container](https://developers.cloudflare.com/containers/). The
container runs the image built from the repository's `Dockerfile`, with the API, console, MCP
server and job worker in one process. A Durable Object owns the container and sends every request
to it, and a cron trigger starts it again within a minute if Cloudflare stops it.

Cloudflare has no Postgres of its own, so you bring one; Padhoc keeps its files in that database
unless you give it an R2 bucket. You need a Workers Paid plan ($5/month) for containers.

## What you need

- **Postgres** with a direct or session-mode connection, because the job queue uses
  `LISTEN/NOTIFY`:
  - Supabase: the *session pooler* string (port 5432, user `postgres.<project>`), which works
    over IPv4.
  - Neon: the direct string, the host without `-pooler`. The worker checks for jobs every few
    seconds, so the compute never sleeps; count on compute hours.
  - DigitalOcean Managed Postgres: allow all trusted sources, since containers have no fixed
    outgoing addresses.
- **A master key**: `openssl rand -base64 32`. Keep a copy; without it the encrypted keys in the
  database can't be read.

## Deploy from the dashboard

1. Fork `padhoc/padhoc` on GitHub.
2. In the Cloudflare dashboard, go to **Workers & Pages → Create application → GitHub** and pick
   your fork.
3. Name the Worker `padhoc` (it must match `name` in `wrangler.jsonc`), set the **Root
   directory** to `deploy/cloudflare`, keep the deploy command `npx wrangler deploy`, and choose
   **Save and Deploy**. The first build makes the container image and takes a few minutes.
4. In the Worker's **Settings → Variables and Secrets**, add two secrets: `PADHOC_DATABASE_URL`
   and `PADHOC_MASTER_KEY`.
5. Open the Worker's `workers.dev` address. The first visit starts the container: it runs the
   migrations and remembers this address as Padhoc's public URL, so expect up to a minute.
6. Create the first admin with the one-time link in the container's logs (see below).

Every push to your fork's main branch deploys again. The Worker notices the new image and restarts
the container once, letting running jobs finish for up to 30 seconds.

## Deploy from a checkout

Needs Node.js 20+ and Docker, which builds the image.

```bash
cd deploy/cloudflare
npm install
npx wrangler login
npm run deploy
npx wrangler secret put PADHOC_DATABASE_URL
npx wrangler secret put PADHOC_MASTER_KEY
```

`npm run check` type-checks the Worker and runs a dry-run deploy. For `wrangler dev`, copy
`.dev.vars.example` to `.dev.vars`; the container then runs in your local Docker.

## The first admin

At its first start, Padhoc prints a one-time link that creates the first admin, valid for 24
hours. It is in the container's logs: **Workers & Pages → Containers**, or the Worker's
**Observability** tab. You can also print a fresh one from a checkout, as long as no user exists
yet:

```bash
PADHOC_DATABASE_URL=... PADHOC_MASTER_KEY=... PADHOC_STORAGE=postgres \
PADHOC_BASE_URL=https://padhoc.<your-subdomain>.workers.dev uv run padhoc-server setup-link
```

## Settings

`wrangler.jsonc` sets the defaults for this shape: files in Postgres, the worker in the same
process, secure cookies, and the client address from `cf-connecting-ip`. Every variable or secret
whose name starts with `PADHOC_` is passed to the container (see `docs/configuration.md`); after
you change one, the next request or cron tick restarts the container with it.

- **A custom domain**: add it to the Worker, then set `PADHOC_BASE_URL` to its address. Without
  that variable, Padhoc keeps the first address it was visited on.
- **Files in R2** instead of Postgres: create a bucket (`npx wrangler r2 bucket create
  padhoc-files`, with `--jurisdiction eu` to keep it in the EU) and an R2 API token with object
  read and write on that bucket. Then set:

  | Variable | Value |
  | --- | --- |
  | `PADHOC_STORAGE` | `s3` |
  | `PADHOC_S3_ENDPOINT` | `https://<account id>.r2.cloudflarestorage.com` (EU: `https://<account id>.eu.r2.cloudflarestorage.com`) |
  | `PADHOC_S3_REGION` | `auto` |
  | `PADHOC_S3_BUCKET` | `padhoc-files` |
  | `PADHOC_S3_PATH_STYLE` | `true` |
  | `PADHOC_S3_ACCESS_KEY`, `PADHOC_S3_SECRET_KEY` | the token's key pair, as secrets |

  Move files that are already in Postgres with `padhoc-server copy-files --from postgres --to s3`
  before you switch.
- **E-mail**: `PADHOC_RESEND_API_KEY` (a secret) and `PADHOC_EMAIL_FROM`.

## Size and cost

The container gets half a vCPU, 1.5 GiB of memory and 4 GB of disk (`INSTANCE` in
`src/index.ts`). Memory and disk are billed for as long as it runs, which is always; CPU only while
it works. Expect about $15 to $20 a month, plan included, plus your Postgres.
