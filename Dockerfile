# Sealpod: one image for the API (+ console + MCP) and the worker.
#   docker run ghcr.io/sealpod/sealpod sealpod-server serve
#   docker run ghcr.io/sealpod/sealpod sealpod-worker

# --- console --------------------------------------------------------------------------------
FROM node:22-alpine AS console
WORKDIR /console
COPY console/package.json console/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY console/ ./
RUN npm run build

# --- python ---------------------------------------------------------------------------------
FROM python:3.12-slim AS python
COPY --from=ghcr.io/astral-sh/uv:0.10 /uv /uvx /bin/
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
# Third-party dependencies first so they cache independently of our own code.
COPY pyproject.toml uv.lock ./
COPY sdk/python/pyproject.toml sdk/python/README.md sdk/python/
COPY core/pyproject.toml core/
COPY api/pyproject.toml api/
COPY worker/pyproject.toml worker/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --all-packages --no-dev --frozen --no-install-workspace
COPY sdk/python sdk/python
COPY core core
COPY api api
COPY worker worker
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --all-packages --no-dev --frozen

# --- runtime --------------------------------------------------------------------------------
FROM python:3.12-slim
LABEL org.opencontainers.image.source="https://github.com/sealpod/sealpod" \
      org.opencontainers.image.licenses="AGPL-3.0-only" \
      org.opencontainers.image.description="Sealpod: sealed snapshots for agents"
RUN groupadd --gid 1000 sealpod && useradd --uid 1000 --gid sealpod --create-home sealpod \
    && apt-get update && apt-get install -y --no-install-recommends curl && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY --from=python --chown=sealpod:sealpod /app /app
COPY --from=console --chown=sealpod:sealpod /console/dist /app/console
COPY --chown=sealpod:sealpod examples /app/examples
ENV PATH="/app/.venv/bin:$PATH" \
    SEALPOD_CONSOLE_DIR=/app/console \
    PYTHONUNBUFFERED=1
USER sealpod
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=5 CMD curl -fsS http://localhost:8000/healthz || exit 1
CMD ["sealpod-server", "serve"]
