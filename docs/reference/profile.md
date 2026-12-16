# Profile reference (`.agent-hq/profile.toml`)

Every key of the project profile, with its type, default, an example and what reads it. Back to the [README](../../README.md).

## Location and loading

- File: `.agent-hq/profile.toml` in the project root (the folder you start Claude in). `/agent-hq:init` writes it
  from the plugin template; after that it is yours to edit.
- Scripts find it in this order: `--profile PATH` → env `AGENT_HQ_PROFILE` → walk up from the current folder looking
  for `.agent-hq/profile.toml`.
- Relative paths in the profile are relative to the folder that contains `.agent-hq/` (the project root).
- Python ≥ 3.9 is enough: the scripts read TOML with `tomllib`, else `tomli`, else a bundled reader.
- Check what was resolved: `hq.py profile` (human-readable) or `hq.py profile --json`; check the whole setup:
  `hq.py doctor` (see [hq.py reference](hq-cli.md)).

**Defaults:** the "Default" column is what `profile.py` uses when a key is missing. The template that `init` copies
sets some keys to other values (noted as "template:"). Keys you leave out of the file fall back to the default, not to
the template value.

**Validation:** a key that is present must have the type of its default (`true/false`, integer, string, list,
table). A broken profile makes every `hq.py` command fail with `error: <path>: …` and makes the guard hook fall back
to its profile-free rules.

## `[project]`

| Key | Type | Default | Example | Read by |
|-----|------|---------|---------|---------|
| `name` | string, **required** | — | `"shop"` | `hq.py profile`, `doctor` |
| `context` | string | `""` | `"Internal web app, ~10k users, revenue-critical"` | lead briefs for `reviewer` and `pr-reviewer` (to weigh risk) |
| `owner` | string, **required** | — | `"Alex"` | leads (how they address you), `Desk.md` header |
| `chat_language` | string | `"en"` | `"de"` | leads, retro, init: language of chat messages and question cards |
| `pr_language` | string | `"en"` | `"en"` | pr-shepherd, issue-writer, pr-reviewer, office lead: PR text, issues, review comments |

## `[work]`

| Key | Type | Default | Example | Read by |
|-----|------|---------|---------|---------|
| `root` | string, **required** | — | `"notes/work"` | every `hq.py` command, leads, archivist, `kb-vault` (`find --work`) |
| `git` | bool | `true` | `false` | `hq.py commit` (does nothing when `false`, or when the work root is not inside a git repo); `hq.py doctor` (✗ when `true` but the work root is in no git repo or is ignored by the repo it is in). The notes either live in their own repo (init runs `git init -b main` in the work root and excludes it from the product repo) or are tracked in the product repo, never ignored and uncommitted |
| `commit_paths_only` | bool | `true` | `true` | documents the commit rule; `hq.py commit` always stages only given or changed paths below the work root |

## `[ids]`

| Key | Type | Default | Example | Read by |
|-----|------|---------|---------|---------|
| `build` | string | `"B"` | `"F"` | every topic command of `hq.py` (topic IDs `B-001`), `hq.py idcheck` (leak pattern) |
| `office` | string | `"O"` | `"R"` | same, for the office team |

Rules: 1–5 uppercase letters or digits, starting with a letter; `build` and `office` must differ. Pick prefixes that
do not collide with your issue tracker's keys, because `idcheck` flags every `<prefix>-NNN` in a diff.

## `[github]`

| Key | Type | Default | Example | Read by |
|-----|------|---------|---------|---------|
| `org` | string | `""` | `"example-org"` | `hq.py metrics --pr name#N` when `name` is no repo key; researcher (`gh search` in the org); init fills it from the repos' remotes |

## `[[repos]]` (one block per repository or subproject)

| Key | Type | Default | Example | Read by |
|-----|------|---------|---------|---------|
| `key` | string, **required**, unique | — | `"web"` | briefs, `hq.py metrics --pr web#123`, `hq.py idcheck web …`, `atlas.py mark-stale --repo web` |
| `path` | string, **required** | — | `"web"`, `"."` or `"apps/web"` | lead (worktrees, work dir), `doctor`, stack guard hook (scope), `atlas.py` |
| `github` | string `owner/repo` | `""` | `"example-org/web"` | `hq.py metrics`, office lead (publishing), `atlas.py mark-stale --pr` |
| `base` | string | `"main"` | `"develop"` | lead (worktree base, `idcheck origin/<base>`), pr-shepherd, `doctor` (branch must exist locally or as `origin/<base>`), `atlas.py stale` |
| `stack` | string or list of strings | `"other"` | `"nextjs"`, `"python"`, `["typescript", "my-layer"]` | stack-skill resolution (below); the `stack-typescript` guard acts only in repos whose stack contains `typescript`, `react` or `nextjs` |
| `stack_skill` | string or list of strings | `""` | `"stack-go:go"`, `["stack-typescript:typescript", "stack-ui"]` | stack-skill resolution: overrides everything else |
| `rules` | list of strings | `[]` | `["CLAUDE.md", ".claude/rules/*.md"]` | briefs: files implementer, test-writer, reviewer and pr-reviewer must read |
| `docs` | list of strings | `[]` | `["README.md", "docs/architecture.md"]` | researcher (entry docs), issue-writer |
| `remote` | string | `"origin"` | `"upstream"` | `atlas.py` only (stale checks compare against `<remote>/<base>`) |

**`path`** is a git checkout or a folder inside one (a subproject of a monorepo). Several entries may share one
checkout and the same `github`. `hq.py profile --json` resolves each entry's checkout as `git_root` and the folder inside
it as `git_subdir` (`""` at the checkout root, `null` outside git). Worktrees are created per checkout from `git_root`;
a work package in a subproject works, installs and runs its gates in `<worktree>/<git_subdir>`. `base` is checked in
that checkout. Only a path outside every git work tree is an error in `doctor`.

**`stack`** is a lowercase kebab-case name (`nextjs`, `go`, `jvm-gradle`), a non-empty list of such names
(`["typescript", "my-layer"]`), or `other` (alone, never in a list).

Built-in stacks and their layers:

| Stack | Loads (base first) | Packs to install |
|-------|--------------------|------------------|
| `typescript` | `stack-typescript:typescript` | `stack-typescript` |
| `react` | + `stack-react:react` | `stack-typescript`, `stack-react` |
| `nextjs` | + `stack-react:react`, `stack-nextjs:nextjs` | `stack-typescript`, `stack-react`, `stack-nextjs` |
| `python` | `stack-python:python` | `stack-python` |

Write the top layer only (`stack = "nextjs"`); listing the bases too (`["typescript", "react", "nextjs"]`) gives the
same result.

**Stack-skill resolution** (the skills a work package in this repo loads, base first; printed per repo by
`hq.py profile` and included as `stack_skills` in `hq.py profile --json`, where `stack_skill` holds only the top
layer for 0.2 callers):

1. `stack_skill`, if set (one name or a list, kept in the given order).
2. Otherwise each `stack` name with its implied bases in front (`nextjs` → typescript, react, nextjs; `react` →
   typescript, react), duplicates dropped, then per name:
   - a built-in pack (table above);
   - any other name `<n>` → the project-local skill `stack-<n>` in `.claude/skills/stack-<n>/SKILL.md`.
3. `other` → no stack skill. Gates and worktree commands for that repo must be in `.agent-hq/learnings.md`.

The 0.2 names `nextjs-pnpm` and `python-uv` no longer exist since 0.5.0. Use `nextjs` and `python`; `hq.py doctor` names them.

See [Add a stack](../how-to/add-a-stack.md).

## `[worktree]`

| Key | Type | Default | Example | Read by |
|-----|------|---------|---------|---------|
| `dir` | string | `".worktrees"` | `".worktrees"` | lead (worktree per WP at `<dir>/<ID>-wp<NN>`, UI check at `<dir>/<ID>-uiv`), init and `doctor` (must be git-ignored) |
| `copy_files` | list of strings | `[]` (template: `[".env.local"]`) | `[".env", ".env.local"]` | lead: copied from the main checkout into new worktrees when present, never committed |

## `[devserver]`

| Key | Type | Default | Example | Read by |
|-----|------|---------|---------|---------|
| `protected_ports` | list of integers | `[]` (template: `[3000]`) | `[3000, 8000]` | lead, ui-verifier, expert (test user), pr-shepherd, archivist: your own servers, never touched |
| `env` | table | `{}` | see below | lead: extra environment for dev servers agents start |

Per-repo environment goes into a sub-table named after the repo key:

```toml
[devserver.env.web]
NEXT_PUBLIC_API_URL = "http://localhost:8010"
```

## `[ui_check]`

| Key | Type | Default | Example | Read by |
|-----|------|---------|---------|---------|
| `enabled` | bool | `false` (template: `true`) | `true` | build lead: run `ui-verifier` for work packages with visible UI changes |
| `design_source` | string | `"none"` | `"figma"` | ui-verifier: with `figma` it reads the named design node via Figma tools if available; otherwise screenshots or specs from the brief |

## `[review]`

| Key | Type | Default | Example | Read by |
|-----|------|---------|---------|---------|
| `max_rounds` | integer | `3` | `2` | lead (review fix rounds), pr-shepherd (bot rounds), core guard hook (bot-round cap on `git push`) |
| `pre_pr_round` | bool | `false` | `true` | build lead: run the stack skill's section "Pre-PR review round" before the first push |
| `extra_gates` | list of strings | `[]` | `["uv run poe complexity"]` | build lead: extra commands it runs by hand with the gates. Older than `[[gates]]` and never enforced; `doctor` warns. Use [`[[gates]]`](#gates-one-block-per-check) instead |
| `contract_pairs` | list of strings | `[]` | `["web:types/api.ts <-> api:app/schemas.py"]` | reviewer and researcher briefs: contract drift between these files is a blocker |

## `[[gates]]` (one block per check)

Checks every change must pass. `gates.py run` runs them, the guard hook refuses a push without a green record. Without any
block for a repo nothing is enforced there. Guide: [Add your own gate](../how-to/add-a-gate.md).

| Key | Type | Default | Example | Meaning |
|-----|------|---------|---------|---------|
| `name` | string, **required** | — | `"mutation"` | Lowercase kebab-case. Unique per repo |
| `run` | string, **required** | — | `"pnpm exec eslint {changed}"` | Command, run by bash in the repo's folder of the worktree; exit code 0 = passed. Placeholders: `{changed}`, `{base}`, `{wt}`, `{project}`. A line `::gate <text>` in its output is the short result |
| `repo` | string | `""` (every repo) | `"web"` | Only for this `[[repos]]` key |
| `files` | list of patterns | `[]` (all files) | `["src/**/*.ts", "!**/*.test.ts"]` | Run only when a changed file matches; these files fill `{changed}`. Relative to the repo's folder; `**/` any folders, `{a,b}` either, a leading `!` excludes |
| `when` | `"wp"` or `"handoff"` | `"wp"` | `"handoff"` | `wp`: in every run. `handoff`: only before the first push of a branch |
| `mode` | `"block"` or `"report"` | `"block"` | `"report"` | `report`: shown, never stops anything |
| `on_fail` | string | `""` (implementer) | `"test-writer"` | Role that gets the output when the gate is red |
| `timeout` | integer > 0 | `900` | `300` | Seconds; then the gate is stopped and red |

Unknown keys are errors, so a typo cannot switch a gate off unnoticed.

## `[loop]`

| Key | Type | Default | Example | Read by |
|-----|------|---------|---------|---------|
| `enforce` | `"block"`, `"warn"` or `"off"` | `"block"` | `"warn"` | guard hook (push gate), Stop hook, `loop.py` (leaving a gate step). See [Customize the loop](../how-to/customize-the-loop.md#make-it-softer-or-turn-it-off) |

The steps themselves are in an optional file of their own, `.agent-hq/loop.toml`.

## `[[review_bots]]`

Review bots on your PRs, read by `pr_watch.py`. Leave it out without one. Guide:
[Watch pull requests](../how-to/watch-pull-requests.md#review-bots).

| Key | Type | Default | Example | Meaning |
|-----|------|---------|---------|---------|
| `name` | string, **required** | — | `"Acme Review"` | Name in the lead's messages (with `login`) |
| `login` | string | `""` (any account) | `"acme-review"` | GitHub account, with or without `[bot]` |
| `ignore` | string | `""` | `"\\b0 findings\\b"` | Regular expression; matching comments wake nobody |

Each block needs `login` or `ignore`.

## `[guardrails]`

| Key | Type | Default | Example | Read by |
|-----|------|---------|---------|---------|
| `read_max_lines` | integer > 0 | `400` | `600` | core guard hook (read brake) |
| `read_only_roles` | list of strings | `["researcher", "reviewer", "expert", "pr-reviewer", "governance-analyst", "Explore"]` | add `"security-auditor"` | core guard hook: agent types the read brake applies to (`role` or `plugin:role`) |

See [Hooks](hooks.md).

## `[limits]`

| Key | Type | Default | Example | Read by |
|-----|------|---------|---------|---------|
| `max_parallel_agents` | integer | `4` | `2` | leads: subagents at once (WPs, panel roles, parallel PR reviews) |
| `context_restart_pct` | integer | `60` | `50` | leads: at about this context use they save the next step, commit and ask you to continue in a fresh session |

## `[external_effects]`

| Key | Type | Default | Example | Read by |
|-----|------|---------|---------|---------|
| `ask` | list of strings | `["gh pr comment", "gh pr review", "gh issue create", "gh issue comment", "gh api -X POST", "gh api --method POST"]` | add `"gh release create"` | leads (always ask first); init merges each entry as `Bash(<cmd> *)` into `permissions.ask` of `.claude/settings.json` |
| `standing_approvals` | list of strings | `[]` (template: `["push own draft PR branch", "fix pushes to own draft PRs", "CI rerun", "archive after merge"]`) | remove `"CI rerun"` | leads: actions they do without asking |
| `api_allow` | list of strings | `[]` | `["repos/acme/web/statuses"]` | core guard, rule (e): `gh api` path prefixes that may write (POST, PUT, PATCH, DELETE, or fields that imply POST) without the guard's ask prompt; matched at a path boundary, a leading `/` is ignored |

Marking a PR ready and merging are always yours, whatever these lists say (the guard hook blocks both).

## `[models]`

Optional per-role model overrides: role name → model alias (`opus`, `sonnet`, `haiku`) or full model id. Read by the
leads and retro (`model-compare` writes its recommendation here) when spawning subagents. Default: `{}`, each role
uses the model in its agent file (see [Roles](roles.md)).

```toml
[models]
reviewer = "opus"
researcher = "haiku"
```

## `[harness.opencode]`, `[harness.codex]`

Which models the roles use outside Claude Code. Without an entry a role uses the model of the session. Read by
`hq.py harness install`, so run that again after a change.

| Key | Type | Default | Meaning |
|-----|------|---------|---------|
| `strong` | string | `""` | Model for expert, implementer, pr-reviewer, reviewer, test-writer |
| `standard` | string | `""` | Model for governance-analyst, issue-writer, pr-shepherd, researcher, ui-verifier |
| `light` | string | `""` | Model for archivist |
| `<role>` | string | — | Model for one role, wins over the three above |

```toml
[harness.opencode]
strong = "provider/large-model"      # as `opencode models` prints it
reviewer = "other-provider/model"    # a second opinion from another provider
```

## `[kb]` (kb-vault and feature-atlas plugins)

| Key | Type | Default | Example | Read by |
|-----|------|---------|---------|---------|
| `root` | string | `""` | `"notes"` | kb-vault: `vault.py` (vault root), written by `/kb-vault:kb-vault-init`; feature-atlas: `atlas.py`, `inventory.py` (they need it) |
| `exclude` | list of strings | `[]` | `["Archive Old"]` | kb-vault: `vault.py find`, vault folders to skip |
| `atlas_dir` | string | `""` (scripts: `"Product/Feature Atlas"`) | `"Product/Feature Atlas"` | feature-atlas: `atlas.py`, `inventory.py`; written by `/feature-atlas:feature-atlas-init`. Atlas folder inside the vault |

`root` and `exclude` belong to kb-vault, `atlas_dir` to feature-atlas. See [Use kb-vault](../how-to/use-kb-vault.md)
and [Build a feature atlas](../how-to/build-a-feature-atlas.md).

## Full example

```toml
[project]
name = "shop"
context = "Customer-facing web shop, ~50k users, payments in scope"
owner = "Alex"
chat_language = "en"
pr_language = "en"

[work]
root = "notes/work"
git = true

[ids]
build = "B"
office = "O"

[github]
org = "example-org"

[[repos]]
key = "web"
path = "web"
github = "example-org/web"
base = "main"
stack = "nextjs"                   # loads stack-typescript, stack-react, stack-nextjs
rules = ["CLAUDE.md", ".claude/rules/*.md"]

[[repos]]
key = "api"
path = "api"
github = "example-org/api"
base = "main"
stack = "go"                       # resolves to the project skill stack-go
rules = ["CLAUDE.md"]
docs = ["docs/architecture.md"]

[worktree]
dir = ".worktrees"
copy_files = [".env.local"]

[devserver]
protected_ports = [3000, 8080]

[ui_check]
enabled = true
design_source = "none"

[review]
max_rounds = 3
contract_pairs = ["web:types/api.ts <-> api:internal/http/schema.go"]

[[gates]]
name = "types"
repo = "web"
run = "pnpm exec tsc --noEmit"

[[gates]]
name = "vet"
repo = "api"
files = ["**/*.go"]
run = "go vet ./..."

[external_effects]
standing_approvals = ["push own draft PR branch", "fix pushes to own draft PRs", "CI rerun", "archive after merge"]
```
