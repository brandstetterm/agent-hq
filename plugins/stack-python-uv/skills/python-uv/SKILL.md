---
name: python-uv
description: Stack knowledge for Python 3.12 service repos managed with uv and checked with pytest and ruff (typically FastAPI, Pydantic/SQLModel, Alembic) — coding conventions, testing, scoped gates, worktree setup, dev-server hygiene, an optional three-pass pre-PR review round and known pitfalls. Loaded by agent-hq roles (implementer, test-writer, reviewer, ui-verifier, pr-shepherd, archivist) for repos whose profile entry has `stack = "python-uv"`.
---

# Stack: Python + uv + pytest + ruff

Agent-hq roles load this skill when their brief names it. Read the sections your role needs. **The repo's own rule files
(profile `repos[].rules`, e.g. `CLAUDE.md`, path-scoped rules) win** where they are more specific or differ.
Placeholders: `<wt>` = the work-package work dir (the worktree, or `<worktree>/<git_subdir>` when the repo is a
subproject folder of a checkout; `hq.py profile --json`), `<git root>` = the checkout the repo lives in,
`<base>` = the base branch from the brief, `<port>` = the port from the brief.
Run everything through `uv run …` so the project's locked environment is used. If the repo defines a task runner
(e.g. `poe`, `make`, `just`), prefer its scoped tasks where they exist.

## Coding conventions
- **Typing (3.12):** full annotations on public functions; built-in generics (`list[str]`, `dict[str, int]`), `X | None`,
  `type` aliases and PEP 695 generics where the repo uses them. No bare `Any` to silence the checker. Follow the repo's
  type checker settings (mypy/pyright) if present.
- **Errors:** no bare `except:` and no silent `except Exception: pass`; catch the narrowest exception, log with context
  via the repo's logger (not `print`), re-raise or map to a domain/HTTP error deliberately.
- **Imports** at module top (lazy imports only with a stated reason, e.g. import cycles or heavy optional deps).
- **FastAPI:** thin route handlers; business logic in services/domain modules. Request/response models are explicit
  Pydantic models (no returning ORM objects or raw dicts). Dependencies via `Depends` for sessions, auth and settings.
  Correct status codes and REST semantics; validate input at the edge. Async routes must not call blocking I/O
  (use async drivers or run in a thread pool).
- **Pydantic / SQLModel:** separate table models from API schemas; use `model_validate`/`model_dump` (v2 API); field
  aliases consistent with the API contract (changes there are contract changes → tell the lead).
- **Database:** one session per unit of work, closed reliably (context manager or dependency); no N+1 queries — batch
  with `select(...).where(col.in_(keys))`; do not share one session across concurrent tasks; add indexes for new query
  patterns.
- **Migrations (Alembic):** every schema change ships its migration; autogenerate, then review the script by hand;
  upgrade and downgrade both work; exactly one head.
- **Reuse before writing:** search for existing services, helpers and patterns (flag evaluation, settings, clients)
  before adding new ones. No new abstraction without a second user.
- **Config and secrets** via the repo's settings object; never hard-coded, never logged.

## Testing
- **pytest**, failing-first. Mirror the source layout as the repo does (e.g. `tests/<package path>/test_<module>.py`);
  reuse its fixtures (`conftest.py`), factories and test clients.
- Async tests: follow the repo's `asyncio_mode` (with `auto`, plain `async def test_…` works; otherwise mark with
  `@pytest.mark.asyncio`).
- Test contracts and behavior: API responses (status, body), decisions, parsing, persisted state. Mock only boundaries
  (LLM and HTTP clients, external services, flag providers, clocks) — never the unit under test, and a mock must never
  fabricate the broken mechanism a regression test guards.
- **Regression tests are red/green-proven:** red with the fix reverted, green with it.
- Test names state the protected behavior. No coverage padding. Parametrize instead of copy-pasting cases.
- Run only what you touched: `uv run pytest <test files or node ids> -q`. Never the whole suite.

## Gates
**Per-WP gates (scoped, in `<wt>`):**
```bash
uv run ruff check <changed files>
uv run ruff format --check <changed files>        # implementer may run `ruff format` on its own files
uv run pytest <affected test files> -q
uv run alembic heads                              # only if migrations changed: must print exactly one head
```
Optional, when the profile or repo defines them: complexity and duplication checks and the type checker on changed files
(e.g. `uv run mypy <changed files>`).

**After merging the base branch** (`git merge origin/<base>`): `uv sync --frozen`, then `uv run ruff check .` once
repo-wide, `uv run alembic heads` (merged migrations often produce two heads → add a merge revision only if the design
allows, otherwise report to the lead); tests stay scoped. Something "already failed before"? Verify on `origin/<base>`.

**Handoff gates (once before the first push):** in addition, the tests of the whole affected package/domain and any
contract or snapshot tests the repo has for touched surfaces.

**Forbidden:** running the full test suite, repo-wide formatting (`ruff format .`) on a feature branch, `--no-verify`,
editing the lockfile by hand, `pip install` into the project environment.

## Worktree
**Create** (lead):
```bash
git -C <git root> fetch origin
git -C <git root> worktree add <worktree.dir>/<ID>-wp<NN> -b <feat|fix>/<slug> <base>
(cd <wt> && uv sync --frozen)    # <wt> = the folder with pyproject.toml (subproject dir in a monorepo)
```
- Each worktree gets its own `.venv` (uv's cache makes this fast). Never share or symlink a venv between checkouts.
- Copy the files from the profile's `worktree.copy_files` (e.g. `.env`) from the repo folder of the main checkout into `<wt>`; never commit them.

**Remove** (archivist): stop own servers by PID, then `git -C <git root> worktree remove <path>`. Uncommitted changes → `blocked`.

## Dev server
- Local infra (database, cache, queues) usually comes from the repo's `docker compose`; start only the services you need
  and never stop containers you did not start.
- Start the API in `<wt>` and remember the PID, e.g.
  `uv run uvicorn <app module>:<app> --port <port> > "${TMPDIR:-/tmp}/api-<port>.log" 2>&1 & echo $!`
  (use the repo's documented start command; add `--factory`/`--reload` as it does). Env from `[devserver.env.<repo key>]`.
- Apply migrations to the local database with `uv run alembic upgrade head` before testing new endpoints.
- Stop **only your own PID** (`kill <PID>`). Never `pkill`/`killall`; `lsof -t -i :<port>` only with `-sTCP:LISTEN`.
  Never touch `devserver.protected_ports`.
- `--reload` spawns a child process; killing the parent PID stops both. Clean up `__pycache__` only if stale bytecode is
  suspected after deleting modules.

## Pre-PR review round
Optional; run it before every PR of this repo when the profile or `.agent-hq/learnings.md` asks for it. Locally, after
rebasing on `origin/<base>`. Three independent read-only passes (reviewer or expert agents), in parallel:
1. **Fresh-eyes diff audit** — sees only `git diff origin/<base>...HEAD`, no earlier reviews. Builds a file map (every
   touched file: role and data flow), lists the business scenarios the change affects, then audits separation of
   concerns, duplication, the repo's rules and REST conventions of new or changed endpoints.
2. **Performance and resources audit** — DB sessions and connections opened/closed, N+1 queries, missing indexes,
   blocking calls in async code, latency on hot paths, memory growth, data leaks across users/tenants, exactly one
   Alembic head.
3. **Beta tester** — calls the real API against the local server and infra (`curl`/httpx) along a scenario matrix
   (happy path, invalid input, auth missing/foreign, concurrency where relevant) and proves effects in the database or
   cache with queries. Feature switches only via local env or patches, never by changing shared flag services.

Findings → implementer (small commits) → lead gates (including the optional complexity/duplication checks) →
re-review of the fix diff only. Same blocker rules as any review.

## Known pitfalls
- Two Alembic heads after merging the base branch — check `alembic heads` after every merge.
- Autogenerate misses server defaults, enum changes and renamed columns (seen as drop + add); review scripts by hand.
- Async session shared across `asyncio.gather` tasks → sporadic errors; one session per task.
- Mocks patched at the wrong import path (`patch` where the name is looked up, not where it is defined).
- Tests leaking state through module-level singletons or caches — reset them in fixtures.
- `uv sync` without `--frozen` may rewrite `uv.lock`; never commit an unintended `uv.lock` change.
- pytest picks up the main checkout's package if the worktree's venv is not used — always `uv run` inside `<wt>`.
