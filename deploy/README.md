# deploy/

| File | Use |
| --- | --- |
| `docker-compose.yml` | The full stack quickstart: API + console + MCP, worker, Postgres (with the demo source), RustFS (S3 API), optional Mailpit. `make up`. |
| `docker-compose.dev.yml` | Backing services only, for running the API and worker from a checkout. `make dev`. |
| `smoke.sh` / `smoke.py` | Starts the stack, seeds the demo, and pushes one snapshot through preview → seal → approval → grant → verification. `make smoke`; also runs in CI. |
| `digitalocean/app.yaml` | DigitalOcean App Platform spec (web service, worker, pre-deploy migration job). |

See [docs/deployment.md](../docs/deployment.md) for production notes.
