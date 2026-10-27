# Sealpod console

The admin console for Sealpod: where humans configure sources, catalogs, destinations and tokens, and approve
deliveries of sealed snapshots. A Vite + React 18 + TypeScript single-page app, styled with Tailwind CSS and
shadcn/ui-style components (Radix primitives) living in `src/components/ui/`.

## Develop

Requires Node 22 and npm 10. The API must be running on `http://localhost:8000` (override with
`SEALPOD_API_URL`); the dev server proxies `/api` and `/mcp` to it so the session cookie is same-origin.

```sh
cd console
npm install
npm run dev        # http://localhost:5173
```

Log in with a workspace member account, or open `/setup?token=...` with the setup token printed in the API
logs on a fresh install.

## Build

```sh
npm run build      # type-checks (tsc -b) and writes dist/index.html + dist/assets/
npm run check      # biome lint + format check
npm run format     # biome format --write
```

The API serves `console/dist` with history fallback: unknown paths return `index.html`, `/assets/*` is
static, and `/api/*`, `/mcp`, `/healthz`, `/readyz` stay with the API.

## Layout

```
src/
  lib/            api.ts (typed client, error envelope, 401 redirect), types.ts, format.ts,
                  auth.tsx (session + role hooks), queries.ts / queries-data.ts (react-query hooks)
  components/     shared pieces (StatusBadge, Fingerprint, SqlBlock, JsonView, PageHeader, ...)
  components/ui/  shadcn-style primitives (button, dialog, select, tabs, toast, ...)
  components/layout/  AppShell (sidebar + top bar with inbox bell polled every 30 s)
  features/       one folder per screen: auth, inbox, approvals, snapshots, deliveries, sources,
                  templates, destinations, purposes, tokens, members, notifications, deletion,
                  audit, settings
```

## Conventions

- Every mutating request sends `Content-Type: application/json` (the API's CSRF rule), even without a body.
- API errors are `{ error: { code, message, details } }`; `ApiError` exposes `code`, `message` and
  `problems` (from `details.problems`). A 401 redirects to `/login` and remembers the intended URL.
- Roles: owner/admin manage, approver decides, viewer reads. Management controls are hidden or disabled for
  roles that lack them; the API enforces the rule regardless.
