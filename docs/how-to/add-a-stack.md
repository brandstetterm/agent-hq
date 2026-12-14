# Add a stack

How to give the team a stack skill for a toolchain that has no pack yet (Go, Rust, Java, Flutter, plain npm …), first in
one project, later as a pack in the marketplace. Back to the [README](../../README.md).

A **stack skill** tells the roles how to code, test, gate, create worktrees and run dev servers in one toolchain. The
lead names it in every brief; implementer, test-writer, reviewer, ui-verifier, pr-shepherd and archivist load it.
Without one, a repo is `stack = "other"` and the gates have to live in `.agent-hq/learnings.md`.

## Path A: let `/agent-hq:new-stack` draft it

Use this for a toolchain the project already has, with lockfiles, CI and a README to learn from.

1. In the project root, run:

   ```text
   /agent-hq:new-stack go api
   ```

   The first argument is the stack name (lowercase kebab-case). The second is the repo key from the profile. Leave
   it out if only one repo has `stack = "other"` or an unknown stack; otherwise the command asks.

2. The command reads the repo without changing anything: lockfiles and manifests, test runner config, lint and
   format config, type checker, CI workflow files, dev commands in README/CONTRIBUTING, existing `CLAUDE.md` and rules.

3. It shows a summary of the draft for `.claude/skills/stack-go/SKILL.md` and asks one question: write it, adjust it,
   or cancel. Commands it could not confirm from a config file or the docs are marked `<!-- unverified -->`. It can
   also run each gate command once to check it, but only after you agree.

4. When you say yes, it writes the file, sets `stack = "go"` for that repo in `.agent-hq/profile.toml` and changes
   nothing else there. Then it runs `hq.py doctor`. If the file already exists, it shows a diff and asks before
   changing it.

5. Read the draft once. Fix every `<!-- unverified -->` line or delete it. A wrong gate command costs a review round
   on every work package.

`/agent-hq:init` suggests this command for every stack it detects but cannot resolve: `go.mod` → `go`, `Cargo.toml`
→ `rust`, `pom.xml` → `jvm-maven`, `build.gradle(.kts)` → `jvm-gradle`, `pubspec.yaml` → `flutter`, `package.json`
with `package-lock.json` → `node-npm`, with `yarn.lock` → `node-yarn`, with `pnpm-lock.yaml` but no `next` dependency
→ `node-pnpm`, `pyproject.toml` without `uv.lock` → `python-pip`. It never runs `new-stack` without asking.

## Path B: write it by hand from the template

1. Copy the template into the project:

   ```bash
   mkdir -p .claude/skills/stack-go
   cp <path to agent-hq>/plugins/agent-hq/templates/stack-pack/SKILL.md .claude/skills/stack-go/SKILL.md
   ```

   (`<path to agent-hq>` is a local clone of this repo.)

2. Set the frontmatter. The `name` must be `stack-<name>`:

   ```markdown
   ---
   name: stack-go
   description: Stack skill for agent-hq roles in go repos — coding conventions, testing, scoped gates, worktree
     setup, dev-server hygiene and known pitfalls. Loaded by implementer, test-writer, reviewer, ui-verifier,
     pr-shepherd and archivist when their brief names it.
   ---
   ```

3. Fill in the seven sections (below). Delete the guidance comments when you are done.

4. Point the repo at it in `.agent-hq/profile.toml`:

   ```toml
   [[repos]]
   key = "api"
   path = "api"
   stack = "go"          # resolves to the project skill stack-go
   ```

5. Verify (see [Verify with `hq.py doctor`](#verify-with-hqpy-doctor)).

## The seven sections

Every stack skill has these `##` headings, **in this order and with these exact names**, so that a brief can say
"read section Gates". A section that does not apply says so in one line (for example "No dev server: this repo is a
library.").

| Section | What goes in it | Who reads it |
|---------|-----------------|--------------|
| `## Coding conventions` | Language level and typing, error handling, imports, framework idioms, data access, migrations, "reuse before writing", config and secrets. Only what the repo's own rules do not already say; repo rules win where they differ. | implementer, reviewer, pr-reviewer |
| `## Testing` | Test framework, file layout (where tests mirror sources), fixtures and helpers, what to mock (boundaries only), how async and time are handled, and the **scoped** command to run only the tests you touched. | test-writer, implementer, reviewer |
| `## Gates` | Four parts: **per-WP gates** (lint, format check, type check, scoped tests, each with `<changed files>` placeholders), **after-merge gates** (what to re-run after merging the base branch, e.g. a dependency sync and one repo-wide lint), **handoff gates** (once before the first push: wider tests of the touched area, contract or snapshot tests), **forbidden commands** (full suite, repo-wide format, `--no-verify`, hand-editing lockfiles). | lead (runs them), implementer, test-writer, pr-shepherd |
| `## Worktree` | **Create**: `git worktree add <worktree.dir>/<ID>-wp<NN> -b <feat\|fix>/<slug> <base>` plus the dependency install that gives each worktree its own environment; copying `worktree.copy_files`. **Remove**: stop own servers by PID, `git worktree remove`, `blocked` on uncommitted changes. | lead, archivist |
| `## Dev server` | Start command with the port from the brief and `echo $!` to record the PID; env from `[devserver.env.<repo key>]`; local infra; stopping **only** the own PID (never `pkill`/`killall`, `lsof -t` only with `-sTCP:LISTEN`, never `devserver.protected_ports`); cache cleanup. Optionally a UI-check mode (mocks and fixtures in a separate `<ID>-uiv` worktree). | lead, ui-verifier, expert (test user) |
| `## Pre-PR review round` | Optional extra review passes before the first push (e.g. fresh-eyes diff audit, performance audit, a tester against the running service). Runs only when profile `review.pre_pr_round = true`. If you have none: "Not used for this stack." | lead |
| `## Known pitfalls` | Short bullets of traps that cost time before: cache folders, generated files, migration heads, port collisions, mocks at the wrong import path. | everyone who loads the skill |

Use placeholders the roles know: `<wt>` (the worktree), `<base>` (base branch from the brief), `<port>` (port from the
brief), `<changed files>`. The two built-in packs are good models:
`plugins/stack-python-uv/skills/python-uv/SKILL.md` and `plugins/stack-nextjs-pnpm/skills/nextjs-pnpm/SKILL.md`.

## How the profile references a stack skill

The lead resolves the skill per repo, in this order:

1. `stack_skill`, if set — an exact skill name (`stack-go` for a project skill, `stack-go:go` for a plugin skill).
2. A built-in pack: `nextjs-pnpm` → `stack-nextjs-pnpm:nextjs-pnpm`, `python-uv` → `stack-python-uv:python-uv`.
3. `stack = "other"` → no stack skill.
4. Any other `stack = "<n>"` → the project skill `stack-<n>` in `.claude/skills/stack-<n>/SKILL.md`.

So for a project skill, `stack = "go"` is enough. Set `stack_skill` only when the skill has another name or lives in a
plugin. `hq.py profile` prints the result per repo (`· skill stack-go`), and the lead copies it into each brief.

## Verify with `hq.py doctor`

Run it from the project (or `/agent-hq:init --check`, which runs the same check):

```console
$ python3 <path to agent-hq>/plugins/agent-hq/scripts/hq.py doctor
✓ repo api: /home/alex/shop/api (base main)
✓ repo api: stack go → stack-go (.claude/skills/stack-go/SKILL.md)
```

Possible results for the stack line:

| Line | Meaning | Fix |
|------|---------|-----|
| `✗ … .claude/skills/stack-go/SKILL.md missing — run /agent-hq:new-stack go api` | `stack = "go"` but no project skill | Path A or B |
| `! … plugin stack-go not installed — claude plugin install …` | `stack_skill` names a plugin skill that is not installed for this project | Install the plugin with `--scope project` |
| `! no stack skill (stack other) — gates must be in .agent-hq/learnings.md` | `stack = "other"` | Add a stack skill, or keep the gates in learnings |

Then try it on a small task: `/agent-hq:build-lead fast: <a small fix in that repo>`. Watch the first gate run: the
lead runs exactly the commands of section Gates.

## Promote it to a marketplace pack

When a second project needs the same skill, move it into this marketplace repo (or your own fork of it) as a pack.

1. **Folder layout** (plugin name `stack-<n>`, skill folder `<n>`):

   ```text
   plugins/stack-go/
   ├── .claude-plugin/plugin.json
   ├── skills/go/SKILL.md            the project skill, moved here
   ├── skills/go/references/*.md     optional: longer material the skill links to
   └── hooks/                        optional guard, see below
   ```

2. **Skill frontmatter:** change `name: stack-go` to `name: go`. Inside a plugin the skill is addressed as
   `stack-go:go`. Remove project facts (repo names, ports, internal URLs); they belong in the profile or in
   `.agent-hq/learnings.md`.

3. **`plugin.json`** from `plugins/agent-hq/templates/stack-pack/plugin.json`. It must declare the dependency on the
   core plugin:

   ```json
   {
     "name": "stack-go",
     "version": "0.1.0",
     "description": "Stack skill for agent-hq roles working in Go repos.",
     "keywords": ["agent-hq", "go"],
     "dependencies": ["agent-hq"],
     "license": "UNLICENSED"
   }
   ```

4. **Marketplace entry:** add it to `plugins` in `.claude-plugin/marketplace.json`:

   ```json
   { "name": "stack-go", "source": "./plugins/stack-go", "description": "Stack knowledge for Go repos." }
   ```

5. **Validate and release:** `claude plugin validate .` and `claude plugin validate plugins/stack-go`, a line in
   `CHANGELOG.md`, then a PR (see [Contributing](../../CONTRIBUTING.md)).

6. **Switch the projects over:**

   ```bash
   claude plugin marketplace update agent-hq
   claude plugin install stack-go@agent-hq --scope project
   ```

   In the profile, set `stack_skill = "stack-go:go"` for the repo (keep `stack = "go"`), delete
   `.claude/skills/stack-go/`, and run `hq.py doctor`.

## Optional: a guard hook

A pack can ship a `PreToolUse` hook that blocks commands which hurt in this toolchain, like `stack-nextjs-pnpm`
blocks full test suites and repo-wide formatting. Copy its shape:

- `hooks/hooks.json`:

  ```json
  {
    "description": "stack-go guard: no full test runs; scope go test to the packages you changed",
    "hooks": {
      "PreToolUse": [
        {
          "matcher": "Bash",
          "hooks": [
            { "type": "command", "command": "python3", "timeout": 10,
              "args": ["${CLAUDE_PLUGIN_ROOT}/hooks/guard_go.py"] }
          ]
        }
      ]
    }
  }
  ```

- `hooks/guard_go.py`: Python 3.9 standard library. Read the hook JSON from stdin (`cwd`, `tool_name`,
  `tool_input.command`). To deny, print
  `{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "stack-go guard: …"}}`
  and exit 0. To allow, exit 0 with no output. **Fail open** on any error.
- **Match commands, not text:** split the command at `;`, `&&`, `||`, `|`, `$(`, backticks; drop quoted strings and
  heredoc bodies; skip `VAR=value` and wrappers like `sudo`/`env`. `guard_nextjs.py` has these helpers to copy.
- **Act only in your repos:** find the profile (env `AGENT_HQ_PROFILE`, else walk up from `cwd`, else from
  `CLAUDE_PROJECT_DIR`) and act only when the command runs inside a `[[repos]]` path with your `stack`. Other repos
  of the same project must not be affected.
- **Say what to do instead** in the deny message, and offer an override with the `AGENT_HQ_` prefix (for example
  `AGENT_HQ_ALLOW_FULL_SUITE=1`) that only the owner uses.
- **Test it:** `hooks/test_guard_go.py` with `unittest`, feeding sample hook JSON, like
  `plugins/stack-nextjs-pnpm/hooks/test_guard_nextjs.py`.

A project skill cannot ship a hook. For a project-only guard, add a `PreToolUse` hook to the project's
`.claude/settings.json` instead, or promote the skill to a pack.

## Related

- [Profile reference](../reference/profile.md) — `stack`, `stack_skill`
- [hq.py reference → doctor](../reference/hq-cli.md#doctor)
- [Hooks reference](../reference/hooks.md)
