#!/usr/bin/env bash
# Start the compose stack, seed the demo workspace and push one snapshot through the chain.
# PADHOC_SMOKE_OVERRIDE names a compose file to layer on top, such as
# deploy/docker-compose.one-container.yml.
set -euo pipefail
cd "$(dirname "$0")/.."
COMPOSE="docker compose -f deploy/docker-compose.yml${PADHOC_SMOKE_OVERRIDE:+ -f $PADHOC_SMOKE_OVERRIDE}"
PORT="${PADHOC_PORT:-8000}"
export PADHOC_BASE_URL="${PADHOC_BASE_URL:-http://localhost:${PORT}}"
export PADHOC_S3_PUBLIC_ENDPOINT="${PADHOC_S3_PUBLIC_ENDPOINT:-http://localhost:${PADHOC_STORAGE_PORT:-9000}}"

$COMPOSE up -d --build
echo "waiting for the API..."
for _ in $(seq 1 60); do
  if curl -fsS http://localhost:${PORT}/readyz >/dev/null 2>&1; then break; fi
  sleep 2
done
curl -fsS http://localhost:${PORT}/readyz

SEED_OUTPUT=$($COMPOSE run --rm seed 2>&1 | tee /dev/stderr)
AGENT_TOKEN=$(echo "$SEED_OUTPUT" | sed -n 's/.*agent token:[[:space:]]*\(ph_agent_[A-Za-z0-9]*\).*/\1/p' | tail -1)
SERVICE_TOKEN=$(echo "$SEED_OUTPUT" | sed -n 's/.*service token:[[:space:]]*\(ph_service_[A-Za-z0-9]*\).*/\1/p' | tail -1)
if [[ -z "$AGENT_TOKEN" || -z "$SERVICE_TOKEN" ]]; then
  echo "could not read tokens from the seed output (already seeded? revoke the demo tokens and retry)" >&2
  exit 1
fi

uv run python deploy/smoke.py --base-url "http://localhost:${PORT}" --agent-token "$AGENT_TOKEN" --service-token "$SERVICE_TOKEN"
