---
name: nextjs
description: Next.js layer (App Router and Pages Router) for TypeScript + React repos — server vs. client components, "use client" boundaries, server actions, route handlers, data fetching and caching, NEXT_PUBLIC_ env vars, `next build` as handoff gate, `next dev` port handling and Next.js pitfalls. Builds on `stack-react:react` and `stack-typescript:typescript` (load typescript, then react, then this). Loaded by agent-hq roles (implementer, test-writer, reviewer, ui-verifier, pr-shepherd, archivist) when their brief names it.
---

# Stack: Next.js (framework layer)

**Builds on `stack-react:react` and `stack-typescript:typescript` — load typescript, then react, then this skill.**
Their rules, toolchain table (`<pm>`, `<x>`), gates, worktree, UI-check mode and pitfalls all apply; this skill only
adds what is specific to Next.js. **The repo's own rule files** (profile `repos[].rules`) win where they are more
specific or differ. Check the installed `next` version in `package.json` before relying on version-specific behavior
(caching defaults and async request APIs changed between majors) and read the repo's `next.config.*`.

## Coding conventions
- **Router:** follow the router the code you touch uses (`app/` = App Router, `pages/` = Pages Router). New routes go
  into the App Router only if the repo already builds new pages there.
- **Server Components by default.** Add `"use client"` only where state, effects, event handlers or browser APIs are
  needed, and push the boundary down: keep client islands small leaf components and pass server-rendered children in
  as `children`/props. Everything imported by a `"use client"` file becomes client code.
- **Props across the boundary are serializable** (plain objects, arrays, primitives, `Date` only if the version
  supports it) — no functions except server actions, no class instances.
- **Keep secrets on the server:** server-only modules import `server-only`; never import them from client files.
  Only `NEXT_PUBLIC_*` variables reach the browser, and they are inlined at build time — never put secrets there, and
  changing them needs a rebuild. Read env through the repo's config module, not ad-hoc `process.env` lookups.
- **Server actions** (`"use server"`): treat every action as a public POST endpoint — authenticate, authorize and
  validate the input (`unknown` → schema) inside the action; return a typed result object for expected errors instead of
  throwing; call `revalidatePath`/`revalidateTag` (or the repo's equivalent) after mutations.
- **Route handlers** (`app/**/route.ts`): typed `Request`/`NextResponse`, validate input, correct status codes, no
  business logic inline (call a service module). Same auth rules as server actions.
- **Data fetching:** follow the repo's pattern (server `fetch` in Server Components, a client data library, or both) —
  never a second one. Be explicit about caching for every server fetch (`cache: "no-store"`, `next: { revalidate }`,
  tags, or the version's cache directive) instead of relying on defaults. Fetch in parallel (`Promise.all`) rather than
  in waterfalls; stream slow parts behind `<Suspense>`.
- **Request APIs:** in recent versions `params`, `searchParams`, `cookies()` and `headers()` are async — `await` them;
  using them opts the route into dynamic rendering.
- **Special files:** `loading.tsx`, `error.tsx` (a client component), `not-found.tsx` and `notFound()`/`redirect()`
  for those states; metadata via `metadata`/`generateMetadata`, not manual `<head>` tags.
- **Built-ins:** `next/link` for internal navigation, `next/image` with width/height or `fill` + `sizes`, `next/font`
  for fonts; `next/navigation` hooks (not `next/router`) in the App Router.
- **Middleware/proxy** stays small and edge-safe (no Node-only APIs); matchers as narrow as possible.

## Testing
- Base and React rules apply. Client components test with Testing Library as usual; mock `next/navigation`
  (`useRouter`, `usePathname`, `useSearchParams`) and `next/headers` at the boundary through the repo's existing mocks.
- Async Server Components are not rendered by Testing Library: test the data/logic they call as plain functions, and
  cover the page through the repo's integration or e2e tests if it has them.
- Server actions and route handlers are tested as functions: call them with typed input, assert the result, status and
  the mocked boundary calls (database, fetch, revalidation).

## Gates
As in `stack-typescript:typescript`, section Gates (scoped `tsc`, lint, tests). Additionally:
- **Handoff gate:** `<pm> run build` (or `<x> next build`) once before the first push — it catches server/client
  boundary errors, invalid exports from route files, serialization errors and type errors in route types that the
  per-WP gates miss. Build output goes to `.next` in `<wt>`; stop the dev server of that worktree first.
- `next lint` was removed in recent versions — use the repo's ESLint/Biome command from the base skill.

## Worktree
As in `stack-typescript:typescript`, section Worktree. `.next` belongs to the worktree and goes with it.

## Dev server
- Start in `<wt>` and remember the PID:
  `<x> next dev -p <port> > "${TMPDIR:-/tmp}/dev-<port>.log" 2>&1 & echo $!` (or the repo's `dev` script with
  `-p <port>` appended as it allows; keep its flags such as `--turbopack`). Env from `[devserver.env.<repo key>]`.
- Next.js silently moves to the next free port when `<port>` is taken — read the actual URL from the log before handing
  it on, and check `lsof -i :<port> -sTCP:LISTEN` before starting.
- Auth redirect URLs (and `NEXTAUTH_URL`-style base URLs) must match the agent's port in the worktree's env file.
- Env files load in order `.env.development.local` → `.env.local` → `.env.development` → `.env`; edits need a restart.
- Stop **only your own PID**; never `pkill`/`killall`; never `devserver.protected_ports`.
- **Cache cleanup:** after deleting temporary harness/repro pages or routes, stop the server, `rm -rf <wt>/.next`, then
  restart — otherwise the dev bundler can panic and reload endlessly.
- UI-check mode and ui-verifier hints: as in `stack-react:react`.

## Pre-PR review round
As in `stack-react:react`, plus for Next.js diffs:
- `"use client"` boundaries as low as possible; no server-only import reachable from a client file.
- Every server action and route handler authenticates, authorizes and validates its input.
- Explicit caching/revalidation for new server fetches; mutations revalidate what they change.
- No secret in a `NEXT_PUBLIC_*` variable; new env keys registered where the repo lists them.
- `<pm> run build` was green.

## Known pitfalls
- **`.next` cache** survives deleted pages → Turbopack/webpack panics and reload loops; `rm -rf .next` and restart.
- **Hydration mismatch:** `Date.now()`, `Math.random()`, locale formatting or `window` checks during render differ
  between server and client → move them into an effect or render them only on the client.
- **Accidental client bundle:** one `"use client"` high in the tree turns the whole subtree into client code and
  ships server libraries to the browser.
- **Stale data after mutations:** a cached fetch or full-route cache keeps serving old data until revalidated.
- **Unexpected dynamic or static rendering:** reading `cookies()`/`headers()`/`searchParams` makes a route dynamic;
  a route without them may be prerendered at build time with build-time data.
- **`NEXT_PUBLIC_*` values are frozen at build time** — a deployed image does not pick up a changed value.
- **`redirect()`/`notFound()` throw** — do not wrap them in `try/catch` that swallows the error.
- **Edge runtime** (middleware, `runtime = "edge"`) lacks Node APIs; libraries using `fs`/`crypto` break there.
- An env guard test can fail in CI when a new `NEXT_PUBLIC_*` key is added without registering it.

## Entry points
- App Router: `app/**/page.tsx` (screens), `layout.tsx`, `app/**/route.ts` (HTTP handlers per method).
- Pages Router: `pages/**/*.tsx` and `pages/api/**` (API routes).
- `middleware.ts` at the root or in `src/` — runs before matching requests (see its `config.matcher`).
- Server actions: functions in files or bodies marked `"use server"`, called from forms and client components.
- `next.config.*` — redirects, rewrites and headers that change where a request lands.
