---
name: python
description: Stack skill for Python repos managed with uv, Poetry or pip/venv, tested with pytest and checked with ruff (or flake8/black) and mypy/pyright when configured — typing rules, testing, scoped gates, worktree setup, dev-server hygiene, an optional three-pass pre-PR review round and known pitfalls, incl. web-service and migration rules where the repo has them. Standalone base layer (builds on no other stack skill). Loaded by agent-hq roles (implementer, test-writer, reviewer, ui-verifier, pr-shepherd, archivist) when their brief names it.
---

# Stack: Python

Agent-hq roles load this skill when their brief names it. Read the sections your role needs. **The repo's own rule files
(profile `repos[].rules`, e.g. `CLAUDE.md`, path-scoped rules) win** where they are more specific or differ.
Placeholders: `<wt>` = the work-package work dir (the worktree, or `<worktree>/<git_subdir>` when the repo is a
subproject folder of a checkout; `hq.py profile --json`), `<git root>` = the checkout the repo lives in,
`<base>` = the base branch from the brief, `<port>` = the port from the brief.

**Detect the toolchain once per WP** (files in `<wt>`) and prefix every command with its `<run>`:

| Marker | Install (frozen) | `<run>` |
|---|---|---|
| `uv.lock` | `uv sync --frozen` | `uv run` |
| `poetry.lock` | `poetry sync` (Poetry ≥ 2; older: `poetry install --sync`) | `poetry run` |
| `requirements*.txt` / no lockfile | `python -m venv .venv && .venv/bin/pip install -r requirements.txt -r requirements-dev.txt` (the files the repo has; `-e .` if it is a package) | `.venv/bin/` prefix, e.g. `.venv/bin/pytest` |

Tools: `ruff` if configured (`[tool.ruff]` / `ruff.toml`), else the repo's `flake8` + `black` (+ `isort`); type checker
`mypy` or `pyright` only if configured. If the repo defines a task runner (`poe`, `make`, `just`, `nox`, `tox`), prefer
its scoped tasks where they exist. Python version: the one in `.python-version` / `requires-python`.

## Coding conventions
- **Typing:** annotations on every public function, method and module-level constant; built-in generics
  (`list[str]`, `X | None`) as far as the repo's minimum Python allows. No bare `Any` at boundaries or to silence the
  checker; `cast()` and `# type: ignore[code]` only with a reason. Follow the repo's checker strictness.
- **External data is typed at the edge:** parse JSON, env, files and API payloads into a `TypedDict`, `dataclass`
  (`frozen=True` for values) or Pydantic model — whichever the repo uses — never pass raw `dict[str, Any]` inward.
- **Closed sets** are `Literal[...]` or `enum.Enum` (`StrEnum` where available), not loose strings. Branch on them
  exhaustively and end with `assert_never` so a new member is a type error:
  ```python
  match shape.kind:
      case "square": ...
      case "rect": ...
      case _: assert_never(shape.kind)   # typing (3.11+) or typing_extensions
  ```
- `Protocol` for duck-typed dependencies; `Final` for constants; `Sequence`/`Mapping` for read-only parameters.
- **Errors:** no bare `except:` and no silent `except Exception: pass`; catch the narrowest exception, log with context
  via the repo's logger (not `print`), re-raise or map to a domain/HTTP error deliberately.
- **Imports** at module top (lazy imports only with a stated reason, e.g. import cycles or heavy optional deps).
- **Web services** (FastAPI, Django, Flask, …): thin handlers, business logic in service/domain modules, explicit
  request/response schemas (no ORM objects or raw dicts out), correct status codes, input validated at the edge.
  Async handlers never call blocking I/O (use async clients or a thread pool).
- **Database:** one session per unit of work, closed reliably (context manager or dependency); no N+1 queries (batch
  with `IN`); never share a session across concurrent tasks; indexes for new query patterns. Every schema change ships
  its migration (Alembic, Django, …), reviewed by hand, upgrade and downgrade working, exactly one head.
- **Reuse before writing:** search for existing services, helpers and settings before adding new ones. One pattern per
  concern — the one the repo has. No new abstraction without a second user.
- **Config and secrets** via the repo's settings object; never hard-coded, never logged. API schema changes are
  contract changes → tell the lead.

## Testing
- **pytest**, failing-first. Mirror the source layout as the repo does (e.g. `tests/<package path>/test_<module>.py`);
  reuse its fixtures (`conftest.py`), factories and test clients.
- Async tests: follow the repo's `asyncio_mode` (with `auto`, plain `async def test_…` works; otherwise mark with
  `@pytest.mark.asyncio` or the repo's anyio marker).
- Test contracts and behavior: return values, raised errors, API responses (status, body), persisted state. Mock only
  boundaries (HTTP and LLM clients, external services, flag providers, clock, randomness) — never the unit under test,
  and a mock must never fabricate the broken mechanism a regression test guards. Prefer `autospec=True` mocks.
- **Regression tests are red/green-proven:** red with the fix reverted, green with it.
- Test names state the protected behavior. No coverage padding. Parametrize instead of copy-pasting cases.
- Every new module with behavior gets its own test file.
- Run only what you touched: `<run> pytest <test files or node ids> -q`. Never the whole suite.
- **Failing-first handover:** if a pre-commit hook runs the type checker or tests and blocks the red tests, hand them
  over **staged, not committed** (never `--no-verify`); the implementer commits them first as `test:`.

## Gates
The repo's profile `[[gates]]` win: `gates.py run` runs them. The commands below are for repos without them and for
writing new entries.

**Per-WP gates (scoped, in `<wt>`):**
```bash
<run> ruff check <changed files>             # flake8 repos: <run> flake8 <changed files>
<run> ruff format --check <changed files>    # black repos: <run> black --check <changed files>; implementer may format its own files
<run> mypy <changed files>                   # only if configured; pyright: <run> pyright <changed files>
<run> pytest <affected test files> -q
<run> alembic heads                          # only if migrations changed: exactly one head (Django: makemigrations --check --dry-run)
```

**After merging the base branch** (`git merge origin/<base>`): reinstall frozen (table above), then the linter once
repo-wide (`<run> ruff check .`), the migration head check (merged migrations often produce two heads → add a merge
revision only if the design allows, otherwise report to the lead); tests stay scoped. Something "already failed
before"? Verify on `origin/<base>`.

**Handoff gates (once before the first push):** the tests of the whole affected package/domain, the type checker on
the affected package, and any contract or snapshot tests the repo has for touched surfaces.

**Forbidden:** running the full test suite (`pytest` without paths, `pytest tests/`), repo-wide formatting
(`ruff format .`, `black .`) on a feature branch, `--no-verify`, editing lockfiles by hand, `pip install` into a
uv/Poetry-managed environment, unpinned `pip install` of new dependencies (add them through the repo's manager).

## Worktree
**Create** (lead):
```bash
git -C <git root> fetch origin
git -C <git root> worktree add <worktree.dir>/<ID>-wp<NN> -b <feat|fix>/<slug> <base>
(cd <wt> && <install from the table>)    # <wt> = the folder with pyproject.toml (subproject dir in a monorepo)
```
- Each worktree gets its own `.venv` (Poetry: `poetry config virtualenvs.in-project true --local` first, or check
  `poetry env info`). Never share or symlink a venv between checkouts.
- Copy the profile's `worktree.copy_files` (e.g. `.env`) from the repo folder of the main checkout into `<wt>`; never
  commit them.

**Remove** (archivist): stop own servers by PID, then `git -C <git root> worktree remove <path>`. Uncommitted changes → `blocked`.

## Dev server
Libraries and CLIs: no dev server. Services:
- Local infra (database, cache, queues) usually comes from the repo's `docker compose`; start only the services you need
  and never stop containers you did not start.
- Start in `<wt>` with the repo's documented command and remember the PID, e.g.
  `<run> uvicorn <module>:<app> --port <port> > "${TMPDIR:-/tmp}/api-<port>.log" 2>&1 & echo $!`
  (Django: `<run> python manage.py runserver <port>`; keep the repo's flags such as `--factory`/`--reload`).
  Env from `[devserver.env.<repo key>]`. Apply migrations to the local database before testing new endpoints.
- Stop **only your own PID** (`kill <PID>`). Never `pkill`/`killall`; `lsof -t -i :<port>` only with `-sTCP:LISTEN`.
  Never touch `devserver.protected_ports`. `--reload` spawns a child; killing the parent PID stops both.

## Pre-PR review round
Only when the profile sets `review.pre_pr_round = true` or `.agent-hq/learnings.md` asks for it. Locally, after
rebasing on `origin/<base>`. Three independent read-only passes (reviewer or expert agents), in parallel:
1. **Fresh-eyes diff audit** — sees only `git diff origin/<base>...HEAD`, no earlier reviews. Builds a file map (every
   touched file: role and data flow), lists the business scenarios the change affects, then audits separation of
   concerns, duplication, typing at boundaries (no raw dicts or bare `Any`, exhaustive `assert_never`), the repo's
   rules and the REST conventions of new or changed endpoints.
2. **Performance and resources audit** — sessions and connections opened/closed, N+1 queries, missing indexes,
   blocking calls in async code, latency on hot paths, memory growth, data leaks across users/tenants, one migration
   head.
3. **Beta tester** (services only) — calls the real API against the local server and infra along a scenario matrix
   (happy path, invalid input, auth missing/foreign, concurrency where relevant) and proves effects in the database or
   cache. Feature switches only via local env or patches, never by changing shared flag services.

Findings → implementer (small commits) → lead gates → re-review of the fix diff only. Same blocker rules as any review.

## Known pitfalls
- Two migration heads after merging the base branch — check after every merge.
- Autogenerated migrations miss server defaults, enum changes and renamed columns (seen as drop + add); review by hand.
- Async session shared across `asyncio.gather` tasks → sporadic errors; one session per task.
- Mocks patched at the wrong import path (`patch` where the name is looked up, not where it is defined).
- Tests leaking state through module-level singletons or caches — reset them in fixtures.
- `uv sync` without `--frozen` / `poetry lock` may rewrite the lockfile; never commit an unintended lockfile change.
- pytest picks up the main checkout's package if the worktree's environment is not used — always `<run>` inside `<wt>`.
- Mutable default arguments (`def f(x=[])`) and naive `datetime`s (no `tzinfo`) — use `None` defaults and aware times.

## Entry points
- Web routes: FastAPI `@app.get(...)` / `@router.post(...)` plus `include_router`; Flask `@app.route` / blueprints;
  Django `urls.py` (`path(...)`, `include(...)`) pointing at views.
- CLI commands: `[project.scripts]` in `pyproject.toml` (Poetry: `[tool.poetry.scripts]`) and `__main__.py`.
- Workers and scheduled jobs: task decorators (e.g. Celery `@shared_task`), queue worker start commands, cron or
  scheduler config in the repo or its deployment files.
