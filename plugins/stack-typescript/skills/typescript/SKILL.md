---
name: typescript
description: Base stack skill for any TypeScript repo (pnpm, npm, yarn or bun; Vitest or Jest; ESLint or Biome) — strong-typing rules, testing, scoped gates with `tsc --noEmit`, worktree setup, dev-server hygiene, a review checklist and known pitfalls. Load it first for every TypeScript work package; the `react` and `nextjs` layers build on it. Loaded by agent-hq roles (implementer, test-writer, reviewer, ui-verifier, pr-shepherd, archivist) when their brief names it.
---

# Stack: TypeScript (base layer)

Agent-hq roles load this skill when their brief names it. Read the sections your role needs. **The repo's own rule files
(profile `repos[].rules`, e.g. `CLAUDE.md`) win** where they are more specific or differ. UI layers (`stack-react:react`,
`stack-nextjs:nextjs`) add to this skill; they never repeat it.
Placeholders: `<wt>` = the work-package work dir (the worktree, or `<worktree>/<git_subdir>` when the repo is a
subproject folder of a checkout; `hq.py profile --json`), `<git root>` = the checkout the repo lives in,
`<base>` = the base branch from the brief, `<port>` = the port from the brief.

**Detect the toolchain once per WP** (from files in `<wt>` or the workspace root) and use its column everywhere below:

| Lockfile | `<pm>` install | `<x>` (run a local bin) | run a script |
|---|---|---|---|
| `pnpm-lock.yaml` | `pnpm install --frozen-lockfile` | `pnpm exec` | `pnpm run <s>` |
| `package-lock.json` | `npm ci` | `npx` | `npm run <s>` |
| `yarn.lock` | `yarn install --immutable` (Berry) / `--frozen-lockfile` (v1) | `yarn` | `yarn <s>` |
| `bun.lock` / `bun.lockb` | `bun install --frozen-lockfile` | `bunx` | `bun run <s>` |

Test runner: `vitest` in `devDependencies` or a `vitest.config.*` → Vitest; `jest` / `jest.config.*` → Jest.
Linter: `biome.json(c)` → Biome (lint + format); else ESLint (+ Prettier if configured). TypeScript only: no new
`.js`/`.jsx` source files, no `allowJs` additions, no `// @ts-nocheck`.

## Coding conventions
**Compiler.** `strict: true` plus `noUnusedLocals`, `noUnusedParameters`, `noImplicitReturns`,
`noFallthroughCasesInSwitch`; `noUncheckedIndexedAccess` where the repo has it. Never weaken `tsconfig` to make code
compile. No `@ts-ignore`; `@ts-expect-error` only in tests, with a reason.

**Model data with types the compiler can check.**
- Variants are a discriminated union with a literal `kind`, not one object with optional fields; narrow by `switch` or
  `===` on the discriminant.
  ```ts
  type Shape = { kind: "square"; size: number } | { kind: "rect"; w: number; h: number };
  ```
- Unions of string literals instead of enums (numeric enums accept any number; `const enum` breaks
  `isolatedModules`).
- `as const` for literal tuples/objects and derive types from them: `const ROLES = ["admin", "user"] as const;
  type Role = (typeof ROLES)[number];`
- `satisfies` checks a literal against a type without widening it: `const routes = {...} satisfies Record<Page, string>`.
- Closed key sets are mapped types over a literal union (`Record<Role, Perm[]>`), not string index signatures.
- Structurally identical IDs get a brand, created only by a constructor function:
  `type UserId = string & { readonly __brand: "UserId" };`
- `readonly` / `Readonly<T>` / `ReadonlyArray<T>` for data that must not change (it protects only that reference).
- `interface` for extendable object shapes, `type` for unions, intersections and mapped types.
- Excess-property checks only apply to fresh literals: annotate the variable at creation, not later.

**Boundaries.** External data (JSON, network, env, `localStorage`, `catch` values, message events) is `unknown` and is
narrowed before use — with the repo's schema library (e.g. zod, valibot) if it has one, else a user-defined guard
`function isUser(x: unknown): x is User`. Inside the app, trust the parsed type. In `catch (e)`, narrow with
`e instanceof Error`. Narrowing does not survive into callbacks: copy the narrowed value to a `const` first.

**Control flow.** Every `switch` over a union ends in an exhaustive default:
```ts
function assertNever(x: never): never { throw new Error(`unhandled: ${JSON.stringify(x)}`); }
switch (s.kind) { case "square": …; case "rect": …; default: return assertNever(s); }
```
Functions that always throw return `never`.

**Generics and inference.** A type parameter must link two positions (param ↔ return, param ↔ param); a generic used
once is a hidden cast. Annotate return types of exported functions; let inference type locals. `Promise<T>`, never
`Promise<any>`.

**Avoid (each use needs a written reason in the PR):** `any` (also implicit), the non-null `!`, `as` casts (annotate
instead; a double cast via `unknown` only at a documented boundary), angle-bracket casts, `Function` / `Object` / `{}`
as types, `export default` (use named exports), `null` where `undefined` works (test both with `== null`).
Type-only imports use `import type { X }`.

**Repo patterns.** Follow the repo's import alias and module layout; no new barrel files unless the folder already uses
them. One data-access / state / error-handling pattern — the one the repo has. Search for existing helpers and types
before writing new ones; derive types (`Pick`, `ReturnType`, `z.infer`) instead of duplicating them. No new abstraction
without a second user. Config and feature flags through the repo's existing mechanism; no new env-based opt-ins
unless the design says so. Hand-maintained API types must match the server schema — contract changes go to the lead.

## Testing
- **Vitest or Jest**, as the repo uses. Mirror the source layout the repo uses (e.g. `tests/unit/<src path>.test.ts`
  or co-located `*.test.ts`); reuse its setup files, helpers, mocks and fixtures.
- Test behavior and contracts (return values, thrown errors, emitted calls at boundaries), not private state.
- Mock boundaries only (network, timers, clock, randomness, browser/OS APIs, external SDKs); never the unit under
  test. Mocks are typed (`vi.mocked(fn)`, `jest.mocked(fn)`), not `as any`.
- Async: `await` every promise; fake timers only with `vi.useFakeTimers()` / `jest.useFakeTimers()` and restored in
  `afterEach`.
- Every new source file with behavior gets its own test file (pure types/constants excepted). Test names state the
  protected behavior. No coverage padding. Type-level guarantees (exhaustive unions) may get an `expectTypeOf` test
  (Vitest) or a `// @ts-expect-error` line with a reason.
- Vitest: run new suites once with `--sequence.shuffle`; Jest: `--randomize` to catch order dependence.
- Run only what you touched: `<x> vitest run <test files>` or `<x> jest <test files>`.
- **Failing-first handover:** the pre-commit hook often runs `tsc`; tests importing a not-yet-existing module fail with
  TS2307. Then hand the tests over **staged, not committed** (never `--no-verify`); the implementer commits them first
  as `test:`.

## Gates
The repo's profile `[[gates]]` win: `gates.py run` runs them. The commands below are for repos without them and for
writing new entries. Template for a mutation-test gate (StrykerJS, changed lines only):
`${CLAUDE_PLUGIN_ROOT}/templates/gates/mutation.py`; its header shows the `run` line.

**Per-WP gates (scoped, in `<wt>`):**
```bash
<x> tsc --noEmit                         # always; or `<x> tsc -p <tsconfig dir> --noEmit` / the repo's typecheck script
<x> eslint <changed files>               # Biome repos: <x> biome check <changed files>
<x> prettier --check <changed files>     # if Prettier is configured; implementer may --write its own files
<x> vitest related --run <changed source files>      # Jest: <x> jest --findRelatedTests <changed source files>
<x> vitest run <mapped test files>                   # Jest: <x> jest <mapped test files>
```
Coverage, if needed, only scoped: `<x> vitest run --coverage --coverage.include=<src files> <test files>` /
`<x> jest --coverage --collectCoverageFrom=<src file> <test files>`.

**After merging the base branch** (`git merge origin/<base>`):
- Reinstall from the lockfile (table above); then the repo's lint script **repo-wide** once (`<pm> run lint`) —
  lint-staged and formatters may have touched merged foreign code. Tests stay scoped.
- New `tsc` errors in files you did not touch → first compare installed `node_modules` with the lockfile (reinstall),
  never bypass hooks.
- Something "already failed before"? Verify it on `origin/<base>` before calling it pre-existing.

**Handoff gates (once before the first push):** the repo's build script if it has one (`<pm> run build`), guard
suites the repo has (e.g. env/config key checks) and the tests of the affected package or area. The profile or
`.agent-hq/learnings.md` may name exact paths.

**Forbidden** (the stack guard hook blocks most of them): `<pm> test`, `<pm> run coverage`, `<pm> run format` or any
other repo-wide test/coverage/format script; argument-less `vitest`/`jest`; directory runs (`vitest run tests/unit`,
`jest src`); `prettier --write .`, `biome … --write .`, `eslint --fix .`; `--no-verify`; editing the lockfile by hand.
A full run only on the owner's explicit request with `AGENT_HQ_ALLOW_FULL_SUITE=1`.

## Worktree
**Create** (lead):
```bash
df -k . | awk 'NR==2 && $4 < 5*1024*1024 {print "WARN: < 5 GB free - clean up old build caches and worktrees"}'
git -C <git root> fetch origin
git -C <git root> worktree add <worktree.dir>/<ID>-wp<NN> -b <feat|fix>/<slug> <base>
(cd <wt> && <pm install from the table>)   # in a workspace/monorepo this installs from the root lockfile
```
- Always a **separate `node_modules`** per worktree. Never symlink `node_modules` from the main checkout — a stale
  install turns the hook's `tsc` red and dev servers fail to start.
- Copy the profile's `worktree.copy_files` (e.g. `.env.local`) from the repo folder of the main checkout into `<wt>`;
  never commit them.

**Remove** (archivist): stop own servers by PID, then `git -C <git root> worktree remove <path>` (removes its
`node_modules`). An old worktree with a `node_modules` symlink: delete the symlink first. Uncommitted changes → `blocked`.

## Dev server
Libraries and CLIs: no dev server. Apps: the UI layer (`react`, `nextjs`) or the repo's `dev`/`start` script in
`package.json` defines it. General rules for any server you start:
- Start in `<wt>`, log to a file and remember the PID:
  `<pm> run dev > "${TMPDIR:-/tmp}/dev-<port>.log" 2>&1 & echo $!` (pass `<port>` as the script expects).
  Add env from the profile's `[devserver.env.<repo key>]`.
- Stop **only your own PID** (`kill <PID>`). Never `pkill`/`killall`; `lsof -t -i :<port>` only with `-sTCP:LISTEN`.
  Never touch `devserver.protected_ports` or ports the brief names as the lead's or owner's.

## Pre-PR review round
Only when the profile sets `review.pre_pr_round = true` or learnings ask for it: one fresh-eyes reviewer pass on
`git diff origin/<base>...HEAD` with this checklist (also the reviewer's checklist in every normal review):
- A new union variant is handled everywhere — `assertNever` makes a miss a compile error.
- No new `any`, `!`, `as`, `@ts-ignore`, `Function`/`{}` types or default exports without a written reason.
- External data enters as `unknown` and is validated at the boundary; no `JSON.parse(...) as T`.
- Exported functions have explicit return types; no widened literal types (`string` where a union was meant) leak out.
- Generics link two positions; no `Promise<any>`; `readonly` where data must not change.
- No duplicated types or helpers that exist elsewhere in the repo; one pattern per concern.
- Tests cover the new behavior, mock only boundaries, and ran scoped; `tsc --noEmit` is green.

## Known pitfalls
- `vitest related` / `jest --findRelatedTests` need source paths, not test paths, and miss tests that reach the source
  only through mocks or path aliases — always add the mirrored test files explicitly.
- Path aliases (`@/…`) must be configured in both `tsconfig` and the test runner config; a missing runner alias looks
  like a missing module.
- `tsc` with project references: `tsc --noEmit` at the root may check nothing — use `tsc -b` or the repo's script.
- `isolatedModules` (Vitest, esbuild, SWC): `const enum` and re-exporting types without `export type` break the build.
- A guard test for env/config keys can fail in CI when a new key is added without registering it.
- `lint-staged` reformats files staged during a merge commit; run the repo-wide lint after merges.
- Low disk space breaks installs and builds silently; check before creating worktrees.
- Port collisions: check with `lsof -i :<port> -sTCP:LISTEN` before starting; pick another port rather than killing.

## Entry points
Where behaviour starts (for researchers and atlas readers), from `package.json`:
- `exports` / `main` / `module` / `types` — the public API of a library package; `bin` — CLI commands.
- `scripts` (`start`, `dev`, `worker`, …) — the files a running process starts from.
- In a monorepo, the workspace list (`pnpm-workspace.yaml` or `workspaces`) names the packages to check.

Sources: typing rules adapted from Basarat Ali Syed, "TypeScript Deep Dive"
(https://basarat.gitbook.io/typescript), licensed CC BY 4.0.
