.DEFAULT_GOAL := help
COMPOSE_DEV := docker compose -f deploy/docker-compose.dev.yml
COMPOSE := docker compose -f deploy/docker-compose.yml

.PHONY: help dev dev-down dev-logs install migrate seed api worker console lint format typecheck test test-fast fixtures up down smoke clean

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

install: ## Install Python workspace (uv) and console dependencies
	uv sync --all-packages
	cd console && npm install
	cd sdk/typescript && npm install

dev: ## Start backing services (Postgres + S3-compatible storage) for local development
	$(COMPOSE_DEV) up -d
	@echo "Postgres on localhost:5433, storage on localhost:9000. Copy .env.example to .env (set SEALPOD_DATABASE_URL to port 5433)."

dev-down: ## Stop backing services and remove their volumes
	$(COMPOSE_DEV) down -v

dev-logs: ## Tail backing service logs
	$(COMPOSE_DEV) logs -f

migrate: ## Apply migrations to SEALPOD_DATABASE_URL
	uv run sealpod-server migrate

seed: ## Seed the demo workspace (requires `make dev` and migrations)
	uv run sealpod-server demo-seed

api: ## Run the API with auto-reload on :8000
	uv run sealpod-server serve --reload

worker: ## Run the worker
	uv run sealpod-worker

console: ## Run the console dev server on :5173 (proxies /api to :8000)
	cd console && npm run dev

lint: ## Ruff + Biome
	uv run ruff check .
	uv run ruff format --check .
	cd console && npm run check
	cd sdk/typescript && npm run check

format: ## Auto-format Python and TypeScript
	uv run ruff check --fix .
	uv run ruff format .
	cd console && npm run format
	cd sdk/typescript && npm run format

typecheck: ## mypy + tsc
	uv run mypy sdk/python/sealpod core/sealpod_core api/sealpod_api worker/sealpod_worker
	cd console && npm run typecheck
	cd sdk/typescript && npm run typecheck

test: ## All tests (needs `make dev` for the database-backed API tests)
	SEALPOD_TEST_DATABASE_URL=$${SEALPOD_TEST_DATABASE_URL:-postgresql://sealpod:sealpod@localhost:5433/sealpod_test} uv run pytest
	cd sdk/typescript && npm test

test-fast: ## Unit tests that need no services
	uv run pytest sdk/python/tests core/tests api/tests/test_mcp_tools.py

fixtures: ## Regenerate the cross-language spec fixtures
	uv run python spec/fixtures/generate.py

up: ## Full stack with Docker Compose (API+console, worker, Postgres, storage, demo source)
	$(COMPOSE) up -d --build
	@echo "Open http://localhost:8000 — the first-run setup link is in: $(COMPOSE) logs api"

down: ## Stop the full stack
	$(COMPOSE) down

smoke: ## Compose smoke test: start the stack, create one snapshot through the API, verify it
	bash deploy/smoke.sh

clean: ## Remove build artefacts
	rm -rf .venv console/dist console/node_modules sdk/typescript/dist sdk/typescript/node_modules .mypy_cache .ruff_cache .pytest_cache
