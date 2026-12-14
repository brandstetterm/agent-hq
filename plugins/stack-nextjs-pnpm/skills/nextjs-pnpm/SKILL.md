---
name: nextjs-pnpm
description: Stack knowledge for Next.js + React + TypeScript repos managed with pnpm and tested with Vitest + Testing Library — coding conventions, testing, scoped gates, worktree setup, dev-server hygiene, UI-check mode and known pitfalls. Loaded by agent-hq roles (implementer, test-writer, reviewer, ui-verifier, pr-shepherd, archivist) for repos whose profile entry has `stack = "nextjs-pnpm"`.
---

# Stack: Next.js + pnpm + Vitest

Agent-hq roles load this skill when their brief names it. Read the sections your role needs. **The repo's own rule files
(profile `repos[].rules`, e.g. `CLAUDE.md`, `.claude/rules/*.md`) win** where they are more specific or differ.
Placeholders: `<wt>` = the work-package work dir (the worktree, or `<worktree>/<git_subdir>` when the repo is a
subproject folder of a checkout; `hq.py profile --json`), `<git root>` = the checkout the repo lives in,
`<base>` = the base branch from the brief, `<port>` = the port from the brief.

## Coding conventions
- **TypeScript strict.** No `any`, no `@ts-ignore`/`@ts-expect-error` without a reason in the comment, no non-null `!`
  to silence the compiler. Prefer narrow types and discriminated unions; derive types instead of duplicating them.
- **Imports and exports:** follow the repo's alias (e.g. `@/`) and export style; prefer named exports; do not add barrel
  files unless the repo already uses them for that folder.
- **App Router / React:** Server Components by default; add `'use client'` only where state, effects or browser APIs are
  needed, and keep client islands small. Data fetching follows the repo's existing pattern (server fetch, SWR, React
  Query, …) — do not introduce a second one. Hooks follow the rules of hooks; effects only for synchronization with
  external systems, not for deriving state. Stable keys in lists. Memoize only where the repo's rules or a measured
  problem call for it.
- **Reuse before writing:** search for existing components, hooks and utilities (shared/UI folders) before creating new
  ones; extend an existing component instead of forking it. No new abstraction without a second user.
- **Validate API boundaries:** parse untrusted responses and inputs at the boundary with the repo's schema library
  (e.g. Zod) and its helper pattern; inside the app, trust the parsed types. Hand-maintained API types must match the
  backend schema — contract changes go to the lead.
- **Styling:** use the design system's tokens (colors, spacing, radii, typography) and its components; never raw hex/rgb
  values or ad-hoc pixel spacing where a token exists. Every color needs its dark-mode counterpart if the app has a dark
  mode. Use the UI library's own props/variants instead of overriding its internals with CSS.
- **Errors visible to users** go through the repo's existing error/notification layer, never `console.error` alone.
- **Feature flags and config** through the repo's existing flag/config mechanism; no new env-based opt-ins unless the
  design says so.
- **Accessibility:** semantic elements, labels for inputs and icon buttons, visible focus, keyboard reachability.

## Testing
- **Vitest + Testing Library.** Mirror the source layout as the repo does (e.g. `tests/unit/<src path>.test.tsx` or
  co-located `*.test.tsx`); use the repo's render helper, mocks and fixtures.
- **Test behavior, not implementation:** query by role/label/text (`getByRole` first), interact with
  `@testing-library/user-event` (`const user = userEvent.setup()`), assert what the user sees or what the contract returns.
  No class-name, snapshot or DOM-structure assertions; no testing of private state.
- **Mocking:** mock boundaries (network, timers, browser APIs) and **your own child components** when testing a parent.
  Never mock the UI library, third-party component libraries or icon wrappers — render them for real. Chart/canvas
  libraries that cannot render in jsdom are the usual exception.
- Async UI: `findBy*` / `waitFor` instead of fixed waits; fake timers only with `vi.useFakeTimers()` and cleaned up.
- Every new source file with behavior gets its own test file (pure types/constants excepted). Test names state the
  protected behavior. No coverage padding.
- Run new suites once with `--sequence.shuffle` to catch order dependence.
- Run only what you touched: `pnpm exec vitest run <test files>`.
- **Failing-first handover:** the pre-commit hook often runs `tsc`; tests importing a not-yet-existing module fail with
  TS2307. Then hand the tests over staged, not committed (never `--no-verify`); the implementer commits them first as `test:`.

## Gates
**Per-WP gates (scoped, in `<wt>`):**
```bash
pnpm exec tsc --noEmit
pnpm exec eslint <changed files>
pnpm exec prettier --check <changed files>          # implementer may use --write on its own files
pnpm exec vitest related --run <changed source files>
pnpm exec vitest run <mapped test files>            # <src> -> mirrored test path
```
Coverage, if needed, only scoped: `pnpm exec vitest run --coverage <test files>`.

**After merging the base branch** (`git merge origin/<base>`):
- `pnpm run lint` **repo-wide** once — lint-staged and formatters may have touched merged foreign code; tests stay scoped.
- New `tsc` errors in files you did not touch → first compare installed `node_modules` with `package.json`/lockfile
  (re-run `pnpm install --frozen-lockfile`), never bypass hooks.
- Something "already failed before"? Verify it on `origin/<base>` before calling it pre-existing.

**Handoff gates (once before the first push):** in addition, run guard suites the repo has (e.g. env/config key checks)
and the integration tests of the affected area when the WP changes page-level components or global providers. The
profile or `.agent-hq/learnings.md` may name the exact paths.

**Forbidden:** `pnpm test`, `pnpm coverage`, `pnpm format` or any other repo-wide test/coverage/format script; directory
runs (`vitest run tests/unit`, `vitest run tests/unit/<area>`, `vitest run tests/integration`); `--no-verify`.

## Worktree
**Create** (lead):
```bash
df -k . | awk 'NR==2 && $4 < 5*1024*1024 {print "WARN: < 5 GB free - clean up old .next folders and worktrees"}'
git -C <git root> fetch origin
git -C <git root> worktree add <worktree.dir>/<ID>-wp<NN> -b <feat|fix>/<slug> <base>
pnpm -C <wt> install --frozen-lockfile    # in a pnpm workspace this installs from the root lockfile
```
- Always a **separate `node_modules`** per worktree (fast with pnpm's store). Never symlink `node_modules` from the main
  checkout — a stale main install turns the hook's `tsc` red and the dev server fails to start.
- Copy the files from the profile's `worktree.copy_files` (e.g. `.env.local`) from the repo folder of the main checkout into `<wt>`; never commit them.

**Remove** (archivist): stop own dev servers by PID, then `git -C <git root> worktree remove <path>` (removes its
`node_modules`). An old worktree with a `node_modules` symlink: delete the symlink first. Uncommitted changes → `blocked`.

## Dev server
- Start in `<wt>` and remember the PID: `pnpm dev -p <port> > "${TMPDIR:-/tmp}/dev-<port>.log" 2>&1 & echo $!`.
  Add env from the profile's `[devserver.env.<repo key>]`.
- If the app's auth needs a redirect URL, set it to the agent's port in the worktree's env file before starting
  (otherwise login breaks on any port other than the default).
- Stop **only your own PID** (`kill <PID>`). Never `pkill`/`killall`; `lsof -t -i :<port>` only with `-sTCP:LISTEN`
  (otherwise it also returns the browser's connections). Never touch `devserver.protected_ports` or ports the brief
  names as the lead's or owner's.
- **Cache cleanup:** after deleting temporary harness/repro pages, stop the server, `rm -rf <wt>/.next`, then restart —
  otherwise the dev bundler can panic and reload endlessly.

**UI-check mode** (lead prepares it before the ui-verifier starts and names it in the brief):
- A separate worktree `<worktree.dir>/<ID>-uiv` on the WP branch, server started with the auth bypass/mock env from the
  profile's `ui_check` settings.
- Feature flags needed for the check are switched on by a **local patch** in the uiv worktree only; fixtures and mock data
  live there too. Never commit them, never put them on the WP branch.
- Mocked auth hides auth paths: if the WP touches auth, login or permission code, the lead puts that on the risk card
  and recommends a local run with real login.

## Pre-PR review round
Optional, not part of the default Next.js flow. If the profile asks for it, use the three-pass round described in the
`stack-python-uv:python-uv` skill with the frontend's gates.

## Known pitfalls
- jsdom has no layout: positions, sizes and overflow are only verifiable in a real browser.
- Turbopack/webpack cache in `.next` survives deleted pages → panics and reload loops; `rm -rf .next`.
- `vitest related` needs source paths, not test paths, and can miss tests that reach the source only through mocks or
  aliases — always add the mirrored test files explicitly.
- A guard test for env/config keys can fail in CI when a new env key is added without registering it.
- `lint-staged` reformats files staged during a merge commit; run the repo-wide lint after merges.
- Port collisions: check with `lsof -i :<port> -sTCP:LISTEN` before starting; pick another port rather than killing.
- Low disk space breaks installs and builds silently; check before creating worktrees.
