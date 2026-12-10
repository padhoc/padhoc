# Padhoc console

The admin console for Padhoc: where humans configure sources, catalogs, destinations and tokens, and approve
deliveries of sealed snapshots. A Vite + React 18 + TypeScript single-page app, styled with Tailwind CSS and
shadcn/ui-style components (Radix primitives) living in `src/components/ui/`.

## Develop

Requires Node 22 and npm 10. The API must be running on `http://localhost:8000` (override with
`PADHOC_API_URL`); the dev server proxies `/api` and `/mcp` to it so the session cookie is same-origin.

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
  components/layout/  AppShell (sidebar on the canvas, page in an inset panel; slim top bar on mobile),
                  Sidebar (app and settings menus that slide past each other), nav.ts (menu items),
                  WorkspaceSwitcher (switch, or create one with CreateWorkspaceDialog),
                  UserMenu (theme: light, dark or system)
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

## Design

- Monochrome only: black, white and greys. Colours are HSL tokens in `src/index.css` (`:root` for light,
  `.dark` for dark); use the token classes (`bg-background`, `text-muted-foreground`, `border`, ...), never
  Tailwind hues. State is shown by shape and weight instead of colour: `StatusBadge` uses a filled dot for
  done, a pulsing dot for in progress, a ring with a dashed outline for waiting and an inverted badge for
  failed.
- The theme is applied before first paint by `public/theme-init.js` and managed by `ThemeProvider`
  (`src/lib/theme.tsx`), stored per browser under `padhoc-theme`.
- The sidebar has two menus. Settings pages are listed in `SETTINGS_NAV` in `components/layout/nav.ts`;
  any route whose first segment is in that list shows the settings menu, every other route the app menu.
- Motion: pages fade up on navigation, the active nav item and tab pills glide, dialogs rise in place and
  `Reveal` animates height for show/hide content. Use the shared easing (`ease-out`, `ease-spring`) and the
  named durations; arbitrary `duration-[...]` values do not reach `transition-duration` because
  tailwindcss-animate also defines `duration-*`. `prefers-reduced-motion` turns animation off globally.
- Inter is bundled through `@fontsource-variable/inter`; the console makes no third-party requests.
