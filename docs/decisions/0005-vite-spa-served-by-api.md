# 0005 — The console is a Vite SPA served by the API container

**Status:** accepted · **Date:** 2026-10-27

## Context

The brief left the choice open between Next.js and a Vite single-page app that the API
container serves as static files. Tailwind and shadcn/ui were already decided.

## Decision

Vite + React + TypeScript, built to static files and served by FastAPI with history fallback.
Same origin as the API, so the session cookie needs no CORS and the CSRF rule stays simple.

## Consequences

- Self-hosting is one container with no Node runtime; App Platform needs one web service.
- No server-side rendering; the console is an authenticated tool, not a public site, so that
  costs nothing.
- In development, Vite proxies `/api` and `/mcp` to the API.
- If a hosted marketing site is ever needed it is a separate project, not this console.
