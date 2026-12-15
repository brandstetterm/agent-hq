# Your first feature with agent-hq

A guided first run: you build a tiny demo project, set agent-hq up in it, let the team fix a bug in the fast lane, and
then take a small feature through a decision round to a draft PR. Back to the [README](../../README.md).

Plan about an hour. At the end you will have two draft PRs on a GitHub repo of your own, and you will have seen every
place where the team stops for you.

> **About the sample output.** Everything the lead prints below is illustrative and shortened. IDs, wording, timings
> and the exact order of steps will differ in your run. The files and folders are real.

## What you need

- Claude Code, `git`, the GitHub CLI `gh` (logged in with `gh auth login`), Python ≥ 3.9, and
  [uv](https://docs.astral.sh/uv/).
- Read access to the agent-hq repository.
- A GitHub account where you can create a private repository.

## 1. Build the demo project

The demo is a workspace folder `greeter/` with one repository inside it: `api/`, a tiny Python web service with one
endpoint, managed with uv and tested with pytest. It contains a deliberate typo.

```bash
mkdir -p greeter/api && cd greeter/api
git init -b main
uv init --app --name greeter-api --no-readme
uv add fastapi
uv add --dev pytest ruff httpx
mkdir -p app tests && touch app/__init__.py
rm -f main.py
```

Create `app/main.py`:

```python
from fastapi import FastAPI

app = FastAPI()


@app.get("/greet")
def greet(name: str = "world") -> dict[str, str]:
    return {"message": f"Helo, {name}!"}
```

Create `tests/test_main.py`:

```python
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_greet_answers_ok() -> None:
    assert client.get("/greet").status_code == 200
```

Append to `pyproject.toml`, so pytest finds the `app` package:

```toml
[tool.pytest.ini_options]
pythonpath = ["."]
```

Check it, commit it and publish it as a private repo of your own:

```bash
uv run pytest -q          # 1 passed
printf '.venv/\n__pycache__/\n.pytest_cache/\n.ruff_cache/\n' > .gitignore
git add -A && git commit -m "chore: initial greeter service"
gh repo create greeter-api --private --source . --push
cd ..                     # back to greeter/, the project root
```

The project root `greeter/` is not a git repository itself; it only holds `api/` and, soon, the team's notes. That
keeps the notes out of your product commits.

## 2. Install the plugins

In `greeter/`:

```bash
claude plugin marketplace add brandstetterm/agent-hq
claude plugin install agent-hq@agent-hq --scope project
claude plugin install stack-python@agent-hq --scope project
```

`--scope project` records the plugins in `greeter/.claude/settings.json`, so they are active only in this project.
`stack-python` is the stack pack for repos like `api/`: it tells the team how to test, gate and run a Python project
(here with uv; pip and Poetry work too). A TypeScript repo would get `stack-typescript`, plus the `stack-react` and
`stack-nextjs` layers for a React or Next.js app.

## 3. Run init

Start Claude Code in `greeter/` and type:

```text
/agent-hq:init
```

The lead inspects the folder and shows what it found:

```text
Detected repos
| key | path | base | github             | stack  |
|-----|------|------|--------------------|--------|
| api | api  | main | <you>/greeter-api  | python |
```

Then it asks one question card. Pick the recommendations:

```text
┌ Owner name        ● <your git user name> (recommended)   ○ Other
├ Chat language     ● en (recommended)                      ○ Other
├ Work root         ● notes/work (recommended)   ○ .agent-hq/work   ○ Other
└ Version the work root with git?   ● Yes, git init (recommended)   ○ No
```

**What appears in your project:**

```text
greeter/
├── .agent-hq/
│   ├── profile.toml        project settings (open it: one [[repos]] block for api, [[gates]] for its tools)
│   └── learnings.md        empty sections Process / Build / Office
├── .claude/settings.json   plugins + "ask first" prompts for gh comments, reviews, issues
├── CLAUDE.md               a short agent-hq block
├── api/                    your repo, untouched
└── notes/work/             the team's notes, its own git repo
    ├── README.md  Desk.md  me/tasks.md
    ├── build/   board.md  resume.md  inbox/  topics/  archive/
    └── office/  (same)
```

**What you do:** open `.agent-hq/profile.toml` and replace the `context` placeholder with one line, for example
`context = "Demo greeting service, no real users"`. Reviewers use it to weigh risk.

## 4. Check the setup

```text
/agent-hq:init --check
```

This runs `hq.py doctor`:

```text
✓ profile /home/you/greeter/.agent-hq/profile.toml (greeter, owner Alex)
✓ work root /home/you/greeter/notes/work
✓ work root /home/you/greeter/notes/work is its own git repository
✓ repo api: /home/you/greeter/api (base main)
✓ repo api: stack python → stack-python:python (plugin stack-python installed)
✓ repo api: gates ruff, format, tests (enforce block)
✓ gh CLI authenticated
✓ git user configured
✓ worktree dir /home/you/greeter/.worktrees: project root is not a git repo, nothing to ignore
doctor: 0 error(s), 0 warning(s)
```

The gates are the checks `init` found in the project (here ruff and pytest). A script runs them on every change, and
nothing is pushed before they are green ([Add your own gate](../how-to/add-a-gate.md)).

Fix any `✗` before you go on; each line says how.

## 5. A fast-lane fix

The greeting says "Helo". Small, clear jobs go through the **fast lane**: no research, no expert panel, no decision
round. Tests, gates and review still run.

```text
/agent-hq:build-lead fast: fix the typo "Helo" in the /greet message
```

```text
lead  B-001 created (fast lane). One work package in api, stack skills stack-python:python.
      Worktree .worktrees/B-001-wp01 on fix/greet-typo from main.
      test-writer: 1 failing test (default greeting is "Hello, world!").
      implementer: green, 1 commit.
      Gates: ruff ✓ · format ✓ · tests ✓
      Reviewer: approve, 0 blockers. Handoff gates ✓ · idcheck clean.
      Draft PR opened.

      REVIEW READY: B-001 · github.com/<you>/greeter-api/pull/1
      Review focus
        app/main.py — the greeting text is the only prod change
      Prod +1/-1 / Tests +4 · 1 review round · agent time 6 min
```

**What appears in `notes/work`:**

```text
notes/work/
├── Desk.md                                  "Review / approval (1): [B-001] greet-typo …"
└── build/
    ├── board.md                             B-001 under "## Review", with the PR link
    ├── resume.md                            B-001: in review, next step: wait for merge
    └── topics/B-001-greet-typo/
        ├── status.md                        where the topic stands; the three files above are made from it
        ├── design.md                        short: goal, the one work package
        ├── ledger.md                        reviewer findings (none) and their decisions
        ├── timelog.md                       one tagged line per phase
        └── packages/WP-01.md                the brief the test-writer and implementer worked from
```

`timelog.md` lines look like this; `hq.py metrics` later reads the tags:

```text
- 2026-03-03 09:14 B-001 [stage=gates blockers=0 min=1] WP-01 gates green
- 2026-03-03 09:16 B-001 [stage=reviewer blockers=0 min=2] WP-01 review round 1: approve
```

**What you do:** open the PR on GitHub, read the "Review focus" section, look at the diff. The lead never merges and
never marks a PR ready; that is yours. If it looks right, mark it ready and merge it.

Back in Claude:

```text
/agent-hq:build-lead continue
```

```text
lead  B-001 merged → metrics written → Done → archivist.
      Archived: build/archive/B-001-greet-typo.md (worktree removed).
      WORKING: nothing open. Give me a task or add one to me/tasks.md.
```

The topic folder is gone; `build/archive/B-001-greet-typo.md` keeps the summary, the decisions, the PR link and a
metrics block. `hq.py list --done` shows it with result and time.

## 6. A feature with a decision round

Now a task where your answer changes the result:

```text
/agent-hq:build-lead Add an optional language to /greet: English, German and French greetings
```

### Research and panel

```text
lead  B-002 created. Researcher is reading app/main.py and the tests.
      Panel level full (the public API contract changes): senior developer, architect, test user.
      Panel agrees on the response shape; two points of dissent go to you.
```

`notes/work/build/topics/B-002-greet-language/` now has `research.md`, `design.md` (Rev 1), `expert-panel.md` and
`panel/<role>.md` per expert.

### The decision round

The lead logs the open questions in the decision log of `design.md`, enters the step Decision (the board follows) and asks:

```text
┌ Decision 1/2 · How does the caller choose the language?
│ ● Query parameter ?lang=de (recommended) — explicit, easy to test, visible in logs
│ ○ Accept-Language header — follows browser settings, harder to test by hand
└ Decision 2/2 · What happens with an unsupported language, e.g. ?lang=xx?
  ● Fall back to English (recommended) — never breaks a caller
  ○ Return 422 — the caller learns about the mistake

USER INPUT REQUIRED: B-002 decisions
```

**What appears in `notes/work`:** `Desk.md` now lists B-002 under "Decision needed" with the question and a link to its design, and
`build/board.md` shows it under `## Decision`. If you close the session now, nothing is lost: the next
`/agent-hq:build-lead continue` asks the same card again.

**What you do:** answer the card. Say you pick the query parameter and, for unknown languages, 422 instead of the
recommendation.

### Design revision and the work packages

```text
lead  Design Rev 2: ?lang=en|de|fr, default en, unknown → 422. 1 work package.
      WP-01 test-writer: 5 failing tests (default, de, fr, unknown → 422, name still applied).
      WP-01 implementer: green, 2 commits.
      Gates ✓. Reviewer: 1 blocker — the 422 response has no test for an empty lang= → fixed,
      re-review of the fix diff ✓.
      Panel review of the whole diff: no blockers.
      Draft PR opened.

      REVIEW READY: B-002 · github.com/<you>/greeter-api/pull/2
      Review focus
        app/main.py — 422 for unknown languages (your decision 2), default stays English
        tests/test_main.py — language matrix incl. empty lang=
      Prod +18/-2 / Tests +41 · 2 review rounds · agent time 21 min
```

The decision log in `design.md` now holds your answers verbatim:

```markdown
| Rev | Date       | Decision                                   | Source                 |
|-----|------------|--------------------------------------------|------------------------|
| 2   | 2026-03-03 | Language via query parameter ?lang=        | owner's chat answer    |
| 2   | 2026-03-03 | Unsupported language returns 422           | owner's chat answer    |
| 2   | 2026-03-03 | Supported: en, de, fr; default en          | lead default           |
```

`ledger.md` holds the reviewer's blocker with its decision (`fixed`) and the commit. No reviewer may reverse your
422 decision later; disagreement would come back to you as a question.

**What you do:** review PR #2. If you want a change, say it in the chat, for example "use 400 instead of 422". The lead
starts a new design revision and round. When you are happy, merge it and run `/agent-hq:build-lead continue` to
archive B-002.

## What you did, and where it lives

| Step | You | The team | Where to look |
|------|-----|----------|---------------|
| Setup | ran `init`, answered one card, filled `context` | detected the repo and stack, wrote profile and skeleton | `.agent-hq/`, `notes/work/` |
| Fast lane | gave a one-line task, reviewed and merged | tests first, implement, gates, review, draft PR | `build/topics/B-001-…`, then `build/archive/` |
| Feature | answered two decisions, reviewed and merged | research, panel, design, WP, gates, review, panel review, draft PR | `design.md` decision log, `ledger.md`, `Desk.md` |

The team stopped for you exactly twice per topic: for decisions and for the draft PR.

## Next steps

- Drop tasks into `notes/work/me/tasks.md` under "Build"; `/agent-hq:build-lead continue` picks them up.
- Let the office team review a PR: `/agent-hq:office-lead review PR #2`.
- Add a check of your own: `/agent-hq:add-gate coverage of changed files at least 80 %`.
- See where a topic stands: install the [loop panel](../how-to/use-the-loop-panel.md).
- After a few topics, run `/agent-hq:retro`.
- Adapt the setup: [Customize for a project](../how-to/customize-for-a-project.md), [Add a stack](../how-to/add-a-stack.md).
- Understand the design: [Why agent-hq works this way](../explanation/why-agent-hq.md).
