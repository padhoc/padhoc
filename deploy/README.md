# deploy/

| File | Use |
| --- | --- |
| `docker-compose.yml` | The full stack quickstart: API + console + MCP, worker, Postgres (with the demo source), RustFS (S3 API), optional Mailpit. `make up`. |
| `docker-compose.one-container.yml` | Layered on the quickstart: one Padhoc container that runs the worker too and keeps files in Postgres, as the one-click deploys do. |
| `docker-compose.dev.yml` | Backing services only, for running the API and worker from a checkout. `make dev`. |
| `smoke.sh` / `smoke.py` | Starts the stack, seeds the demo, and pushes one snapshot through preview → seal → approval → grant → verification. `make smoke`; `PADHOC_SMOKE_OVERRIDE=deploy/docker-compose.one-container.yml` for the one-container shape. Both run in CI. |
| `digitalocean/app.yaml` | DigitalOcean App Platform in one container with a dev database, from your GitHub repository. The same app as the Deploy button (`../.do/deploy.template.yaml`). |
| `digitalocean/deploy.sh` | Creates that app with `doctl`: generates the master key, waits for the deploy, prints the setup link. |
| `digitalocean/app.production.yaml` | The larger App Platform shape: managed Postgres, Spaces and a separate worker. |
| `cloudflare/` | A Worker and a container for Cloudflare, with Postgres from elsewhere. See its README. |

See [docs/deployment.md](../docs/deployment.md) for production notes.
