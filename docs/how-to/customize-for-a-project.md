# Customize for a project

How to adapt agent-hq to one project: the profile keys people change most, project rules in `learnings.md`, what
needs your approval, worktrees, dev servers, UI checks, IDs, languages and models. Back to the [README](../../README.md).

Everything project-specific lives in two files in your project. The plugins contain no project facts and you never
edit them.

| File | Holds | Edited by |
|------|-------|-----------|
| `.agent-hq/profile.toml` | Machine-readable settings: repos, stacks, work root, IDs, limits, external effects | you (and `init`, `kb-vault-init`, `feature-atlas-init`, `new-stack`, which only add) |
| `.agent-hq/learnings.md` | Project rules in plain words, one bullet each | `/agent-hq:retro` after your approval, or you |

After every change, check it:

```bash
python3 <path to agent-hq>/plugins/agent-hq/scripts/hq.py doctor
```

or `/agent-hq:init --check` inside Claude Code. The full key list with defaults is in the
[profile reference](../reference/profile.md).

## Describe the product for the reviewers

```toml
[project]
context = "Internal web app, ~10k users, handles payroll data"
```

This one line goes into every `reviewer` and `pr-reviewer` brief so they weigh risk. `init` leaves a placeholder; fill
it in.

## Add rules only this project needs (`learnings.md`)

The leads read `.agent-hq/learnings.md` at every start and pass the relevant rules into briefs. On conflict with the
generic process, this file wins for this project. Write each rule as the rule itself, not as the story behind it:

```markdown
## Build
- In `web`, every new API call goes through `lib/api/client.ts`; never call `fetch` directly.
- In `api`, money amounts are integers in cents; never use floats.
- Before a PR that changes database models, run `uv run alembic check` in `api`.

## Office
- PR review comments are in the PR thread's language.
```

A check a command can answer does not belong here but into `[[gates]]`, where it is enforced
([Add a gate](add-a-gate.md)).

Typical content: conventions the repo rules do not state, owner
preferences you keep repeating. For a repo with `stack = "other"`, the gates and worktree commands of that repo go here.
`/agent-hq:retro` proposes new bullets from your repeated corrections; see [Where learnings go](../explanation/learnings.md).

## Gates: what every change must pass

```toml
[[gates]]
name = "lint"
repo = "api"
files = ["**/*.py"]
run = "uv run ruff check {changed}"
```

`init` writes gates for the tools it finds; `/agent-hq:add-gate` adds your own. A branch is pushed only when they are
green for its last commit. Guide: [Add your own gate](add-a-gate.md). The order of steps around them:
[Customize the loop](customize-the-loop.md). Bots that review your PRs:
[Watch pull requests](watch-pull-requests.md#review-bots).

## Decide what needs your yes (`[external_effects]`)

```toml
[external_effects]
ask = ["gh pr comment", "gh pr review", "gh issue create", "gh issue comment", "gh api -X POST", "gh api --method POST"]
standing_approvals = ["push own draft PR branch", "fix pushes to own draft PRs", "CI rerun", "archive after merge"]
```

- **`ask`**: command prefixes the leads always ask you about first, then run only the exact text you approved. Add
  what else has an effect outside your machine in your setup, for example `"gh release create"`, `"gh workflow run"`,
  a deploy CLI or a chat-posting tool.
- **`standing_approvals`**: what the leads do without asking. Remove an entry to be asked every time (for example
  `"CI rerun"`).
- Merging and marking a PR ready are never on either list: they are always yours, and the guard hook blocks them.

`init` also turns every `ask` entry into a permission prompt: it merges `Bash(<cmd> *)` into `permissions.ask` of
`.claude/settings.json`, so Claude Code itself asks before such a command runs. When you add an entry later, re-run
`/agent-hq:init` (it merges missing entries and keeps everything else) or add the line by hand:

```json
{ "permissions": { "ask": ["Bash(gh release create *)"] } }
```

Removing an entry from the profile does not remove the permission rule; delete it from `.claude/settings.json` too.

## Worktrees

```toml
[worktree]
dir = ".worktrees"
copy_files = [".env.local", ".env.test"]
```

- Each work package gets its own worktree at `<dir>/<ID>-wp<NN>` with its own dependency install; the UI check gets
  `<dir>/<ID>-uiv`. The archivist removes them when the topic is done.
- `dir` must be ignored by the git repo it lies in. `doctor` warns if not. Init asks once and adds it where you choose:
  `.git/info/exclude` (local to your clone, recommended) or `.gitignore` (shared with the team).
- `copy_files` are copied from the main checkout into new worktrees when present, never committed. List the env files
  your app needs to start and to run tests.

## Monorepos

One git checkout can hold several projects with different stacks. Give each one its own `[[repos]]` entry whose
`path` is the subfolder; the entries share the checkout and its `github`:

```toml
[[repos]]
key = "web"
path = "apps/web"
github = "example-org/acme"
base = "main"
stack = "nextjs"
rules = ["../../CLAUDE.md"]

[[repos]]
key = "worker"
path = "services/worker"
github = "example-org/acme"
base = "main"
stack = "python"
```

- `/agent-hq:init` proposes these entries itself: it scans workspace members (`pnpm-workspace.yaml`, `package.json`
  `"workspaces"`, else `apps/*`, `packages/*`, `services/*`, `libs/*`) and adds the root only if it has a code stack
  of its own. A member's lockfile may sit at the checkout root (a pnpm workspace).
- `hq.py profile` shows `subproject apps/web of <checkout>`; `doctor` checks the base branch in that checkout.
- Worktrees belong to the checkout: a work package gets one worktree of the whole repo and works in
  `<worktree>/apps/web` (or `services/worker`). Gates run there. A change that touches both subprojects is one branch
  and one PR, with one work package per subproject.
- `copy_files` are taken from the subproject folder of the main checkout.

## Dev servers

```toml
[devserver]
protected_ports = [3000, 8000]

[devserver.env.web]
NEXT_PUBLIC_API_URL = "http://localhost:8010"
```

- `protected_ports`: the ports of **your** running servers. No agent starts on them, stops them or kills anything
  there. Note that the default without this key is an empty list.
- Agents start their own servers on other ports, record the PID and stop only that PID. The guard hook blocks
  `pkill`, `killall` and `lsof -t` without `-sTCP:LISTEN`.
- `[devserver.env.<repo key>]`: extra environment for servers agents start in that repo, for example to point the
  frontend at an agent-started backend.

## UI check

```toml
[ui_check]
enabled = true
design_source = "figma"     # or "none"
```

- `enabled = true`: work packages that change visible UI get a `ui-verifier` run in a real browser (measured layout,
  light and dark, narrow width). The lead prepares a separate worktree with mock data and local flag patches for it.
- `design_source = "figma"`: the verifier reads the design node named in the brief through Figma tools if the session
  has them. With `"none"` it compares against screenshots or specs in the brief; without any reference the result is
  "not verifiable", never a pass.
- Turn it off for back-end-only projects.

## Topic IDs

```toml
[ids]
build = "F"
office = "R"
```

Topic IDs are `<prefix>-NNN` (`F-001`). Prefixes are 1–5 uppercase letters or digits and must differ between the
teams. Choose prefixes that do not look like your issue tracker's keys: `hq.py idcheck` blocks every `<prefix>-NNN`
from reaching product code, commit messages and PR text. Change them only before the first topic, or old topics will
no longer match.

## Languages

```toml
[project]
chat_language = "de"   # what the lead writes to you, including question cards
pr_language = "en"     # PR text, issues, review comments — everything others read on GitHub
```

Everything published to GitHub uses `pr_language`, whatever language you chat in.

## Models

Each role has a model in its agent file (see [Roles](../reference/roles.md)). Override per project:

```toml
[models]
reviewer = "opus"
researcher = "haiku"
pr-shepherd = "sonnet"
```

Values are aliases (`opus`, `sonnet`, `haiku`) or full model ids. `/agent-hq:retro model-compare` re-runs a finished
work package with another model and proposes an entry here.

## Review and limits

```toml
[review]
max_rounds = 2                       # review fix rounds and bot rounds before the rest goes to you
pre_pr_round = true                  # run the stack skill's "Pre-PR review round" before the first push
contract_pairs = ["web:types/api.ts <-> api:app/schemas.py"]

[limits]
max_parallel_agents = 3
context_restart_pct = 50
```

- `contract_pairs` tells researcher and reviewer which files on two repos must change together; drift is a blocker.
- `max_rounds` also caps bot-review pushes (guard hook).
- Lower `max_parallel_agents` if your machine struggles with several installs and dev servers at once.

## Related

- [Profile reference](../reference/profile.md)
- [Add a stack](add-a-stack.md) · [Add a role](add-a-role.md)
- [Hooks reference](../reference/hooks.md)
