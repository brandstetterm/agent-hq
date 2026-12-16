# agent-hq — build conventions (source of truth for all plugin files)

Every file in this repo follows these rules. If a rule here and a source file disagree, this file wins.

## 1. Language and tone
- All plugin text is **English**: prompts, descriptions, templates, script output, column names, comments.
- The lead talks to the owner in the profile's `chat_language` (e.g. `de`). Artifacts written for GitHub
  (PR text, issues, review comments) use `pr_language` (default `en`).
- No names of projects, products, people, organizations, libraries specific to one project, ticket numbers or
  internal IDs from the project a learning came from. State the general rule, without the incident reference.
  Placeholders in examples: `Acme`, `web`, `api`, `B-014`.
- Say "the owner" (the human product owner). In prompts the lead may refer to them by `owner` from the profile.

## 2. Repository layout
```
agent-hq/                                  marketplace repo
  .claude-plugin/marketplace.json
  .github/workflows/ci.yml  scripts/ci_check_refs.py   CI: unit tests (3.9, 3.12), manifests, plugin-root refs
  docs/CONVENTIONS.md  docs/{tutorial,how-to,reference,explanation}/  docs/visuals.html  docs/team.html  docs/loop-panel.mjs
  plugins/
    agent-hq/                              core plugin (name: agent-hq)
      .claude-plugin/plugin.json
      process/process.md                   the loop (build + office), review rules, gates principle
      process/contracts/lead.md  member.md
      process/harness.md                   how Claude Code, OpenCode and Codex do what the texts ask for
      harness/opencode.js                  plugin that connects the hooks in OpenCode
      templates/topic/*.md                 research, design, work-package, ledger, decision-round, expert-panel, review-note
      templates/work/**                    skeleton copied by init into work_root
      templates/profile.toml               profile template copied by init
      templates/claude-md-snippet.md       block init appends to the project's CLAUDE.md
      templates/stack-pack/SKILL.md  plugin.json   stack-skill template (new-stack drafts from it; pack promotion)
      skills/build-lead/SKILL.md
      skills/office-lead/SKILL.md
      skills/retro/SKILL.md
      skills/init/SKILL.md
      skills/new-stack/SKILL.md            drafts a project-local stack skill .claude/skills/stack-<name>/
      agents/<role>.md                     11 roles (see §6)
      skills/add-gate/SKILL.md             adds a [[gates]] entry, tries it, starts it in report mode
      process/loop.toml                    the build loop as a graph (project changes: .agent-hq/loop.toml)
      scripts/hq.py  scripts/profile.py  scripts/gates.py  scripts/loop.py  scripts/pr_watch.py
      scripts/test_*.py  scripts/_fixture.py (test project shared by the tests)
      hooks/hooks.json  hooks/guard.py  hooks/loop_stop.py  hooks/test_*.py
    loop-panel/                            plugin (name: loop-panel), depends on agent-hq; a mod (TypeScript)
      hooks/hooks.json  hooks/register.tsx  layout.ts  gates.ts  *.test.ts(x)  types/index.d.ts
      scripts/export.py                    finds the installed core and runs its `loop.py export`
    stack-typescript/                      plugin (name: stack-typescript), depends on agent-hq; base layer
      skills/typescript/SKILL.md (+ references/*.md)
      hooks/hooks.json hooks/guard_typescript.py hooks/test_guard_typescript.py
      templates/gates/mutation.py          gate script that add-gate copies into a project
    stack-react/                           plugin (name: stack-react), layer on stack-typescript
      skills/react/SKILL.md
    stack-nextjs/                          plugin (name: stack-nextjs), layer on stack-react + stack-typescript
      skills/nextjs/SKILL.md
    stack-python/                          plugin (name: stack-python), depends on agent-hq
      skills/python/SKILL.md (+ references/*.md)
    kb-vault/                              plugin (name: kb-vault), depends on agent-hq
      skills/kb-vault/SKILL.md (+ references/zones.md)  skills/kb-vault-init/SKILL.md
      scripts/vault.py (find, init)  scripts/_toml.py  scripts/test_vault.py
      templates/vault/**
    feature-atlas/                         plugin (name: feature-atlas), depends on kb-vault
      skills/feature-atlas/SKILL.md (+ references/atlas.md)  skills/feature-atlas-init/SKILL.md
      skills/atlas-build/SKILL.md (+ references/areas.md, briefs.md)
      scripts/atlas.py (find, owner, deps, stale, marked, mark-stale, index, init)  scripts/inventory.py
      scripts/_toml.py  scripts/test_atlas.py  scripts/test_inventory.py
      templates/atlas/**  CARD_SPEC.md  READER_SPEC.md
```

## 3. Paths and variables
- Plugin files are read-only at runtime (install cache, replaced on update). Never write into them.
- In skill and agent Markdown, reference plugin files as `${CLAUDE_PLUGIN_ROOT}/…`
  (e.g. `${CLAUDE_PLUGIN_ROOT}/process/process.md`, `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/hq.py …`).
  Claude Code substitutes it in skill/agent bodies and hook commands. It is NOT set as an env var in Bash.
- Skills, roles and contracts stay neutral: "question card", "start role `agent-hq:<role>`", "in the background". Tool names of
  one harness belong only in `process/harness.md`.
- `scripts/harness.py` generates the files for OpenCode and Codex from the skills and roles: frontmatter stays one line per
  key, a role's `model` is `opus` (strong), `sonnet` (standard) or `haiku` (light).
- Cross-plugin references (a stack skill or a kb-vault/feature-atlas script from a core prompt) go by **skill name**,
  never by path:
  `agent-hq:…`, `stack-typescript:typescript`, `stack-react:react`, `stack-nextjs:nextjs`, `stack-python:python`,
  `kb-vault:kb-vault`, `feature-atlas:feature-atlas`.
- Project-side files:
  - `.agent-hq/profile.toml` at the project root (the folder Claude is started in) — machine-readable profile.
  - `.agent-hq/learnings.md` — project-specific rules the retro adds (free Markdown, one bullet per rule).
  - `.agent-hq/loop.toml` (optional) — changes to the loop graph; `.agent-hq/gates/` (optional) — gate scripts.
  - `.agent-hq/.state/` — runtime state of gates.py, loop.py and pr_watch.py; ignores itself in git.
  - `work_root` (from the profile) — the notes folder.
- Scripts find the profile by: `--profile PATH` → env `AGENT_HQ_PROFILE` → walk up from cwd looking for
  `.agent-hq/profile.toml`. All scripts and hooks of the core use `Profile.for_checkout`: from a team
  worktree that is the profile beside the main checkout, never the worktree's own copy. Relative paths in the profile are relative to the folder that contains `.agent-hq/`.
- Plugin `userConfig` is NOT used (its values are stored per user, not per project). All config is in the profile.

## 4. Profile (`.agent-hq/profile.toml`) — schema
Scripts must run on Python ≥ 3.9 (macOS system python): they read it with `tomllib`, else `tomli`, else the bundled `scripts/_toml.py`. Keys (all optional unless marked):
```toml
[project]
name = "Example"                 # required
context = "Internal web app, ~10k users"   # one line, used in reviewer/pr-reviewer briefs
owner = "Alex"                   # required: how the lead addresses the product owner
chat_language = "en"             # language of chat messages and question cards
pr_language = "en"               # language of PR text, issues, review comments

[work]
root = "notes/work"              # required: work_root, relative to the project root
git = true                       # commit work_root after each stop: own repo in work_root, or tracked (not ignored) in the product repo
commit_paths_only = true         # commit only paths the session touched (no `git add -A`)

[ids]
build = "B"                      # topic prefix build team -> B-001
office = "O"                     # topic prefix office team -> O-001

[github]
org = "example-org"

[[repos]]
key = "web"                      # short alias used in briefs and `hq.py metrics --pr web#123`
path = "web"                     # checkout or subproject folder (e.g. "apps/web"), relative to project root
github = "example-org/web"
base = "main"                    # default base branch for new work
stack = "nextjs"                 # kebab-case name, list of names (["typescript", "my-layer"]) or other (§7)
stack_skill = ""                 # optional: exact skill(s) to load, a name or a list, e.g. "stack-go" or "my-plugin:go"
rules = ["CLAUDE.md", ".claude/rules/*.md"]   # files the implementer/reviewer must read
docs = []                        # entry docs for researchers

[worktree]
dir = ".worktrees"               # relative to project root; worktree = <dir>/<ID>-wp<NN>
copy_files = [".env.local"]

[devserver]
protected_ports = [3000]         # the owner's own servers: never touch
env = {}                         # extra env for agent-started dev servers (per repo key: [devserver.env.web])

[ui_check]
enabled = true
design_source = "figma"          # figma | none

[review]
max_rounds = 3
pre_pr_round = false             # run the stack skills' "Pre-PR review round" before the first push
extra_gates = []                 # legacy: run by hand, not enforced; use [[gates]]
contract_pairs = []              # e.g. ["web:types/api.ts <-> api:app/schemas.py"]

[[gates]]                        # one block per check; run by gates.py, enforced by the guard hook
name = "types"                   # required, kebab-case, unique per repo
run = "pnpm exec tsc --noEmit"   # required; placeholders {changed} {base} {wt} {project}
repo = "web"                     # default: every repo
files = []                       # patterns; default: all changed files
when = "wp"                      # wp | handoff
mode = "block"                   # block | report
on_fail = ""                     # role that gets the output; default implementer
timeout = 900

[loop]
enforce = "block"                # block | warn | off

[[review_bots]]                  # read by pr_watch.py; needs login or ignore
name = "Acme Review"
login = "acme-review"
ignore = "\\b0 findings\\b"

[guardrails]
read_max_lines = 400
read_only_roles = ["researcher", "reviewer", "expert", "pr-reviewer", "governance-analyst", "Explore"]

[limits]
max_parallel_agents = 4
context_restart_pct = 60

[external_effects]               # actions that always need the owner's explicit yes
ask = ["gh pr comment", "gh pr review", "gh issue create", "gh issue comment", "gh api -X POST", "gh api --method POST"]
standing_approvals = ["push own draft PR branch", "fix pushes to own draft PRs", "CI rerun", "archive after merge"]
api_allow = []                   # gh api path prefixes the guard lets write without asking

[models]                         # optional per-role overrides, alias or full id
# reviewer = "opus"

# Models outside Claude Code (hq.py harness install). Empty: the model of the session. strong = expert, implementer, reviewers,
# test-writer; light = archivist; standard = the rest. A role name works too.
# [harness.opencode]
# strong = "provider/large-model"
# [harness.codex]
# strong = "large-model"

[kb]                             # only used with the kb-vault (root, exclude) and feature-atlas (atlas_dir) plugins
root = "notes"                   # vault root (work.root usually sits inside it)
atlas_dir = "Product/Feature Atlas"
```

## 5. Work root layout (scaffolded by init from `templates/work/`)
```
<work_root>/
  README.md                 zone rules
  Desk.md                   generated: what waits on the owner
  me/tasks.md               owner's inbox (sections: Build, Office, Taken over)
  build/  office/
    board.md                generated; columns: Backlog, Research, Decision, Design, Ready, In Progress, Review, Done
    resume.md               generated: open topics with question and next step, open follow-ups
    inbox/  topics/<ID>-<slug>/status.md …  archive/<ID>-<slug>.md
  .gitignore                screenshots, pdf, export/, logs, *.pid, the generated files
```
The state of a topic lives only in its `status.md` (fields: `docs/reference/hq-cli.md`), that of a finished one in the
frontmatter of its archive note. Everything that lists topics is generated from them by `topics.py`: no prompt reads or
edits `board.md`, `resume.md` or `Desk.md`, and no second file may hold the same fact. Files shared by sessions are
replaced atomically (`topics.write_text`), never edited in place.
Links are plain Markdown links, never `[[wiki links]]`.

## 6. Agents (core, 11 roles)
Names: `researcher, expert, reviewer, archivist, pr-shepherd, issue-writer, pr-reviewer, governance-analyst,
implementer, test-writer, ui-verifier`. In prompts they are spawned as `subagent_type: "agent-hq:<role>"`.
Frontmatter allowed in plugin agents: `name, description, model, effort, tools, disallowedTools, skills, color,
maxTurns`. Do NOT use `permissionMode`, `hooks`, `mcpServers` (ignored in plugins). Models as aliases
(`opus`, `sonnet`, `haiku`). Every agent body starts by reading
`${CLAUDE_PLUGIN_ROOT}/process/contracts/member.md` and its brief.
Stack knowledge is never in an agent body: implementer, test-writer, reviewer, ui-verifier, pr-shepherd and
archivist load the stack skills named in their brief — all of them, base first; a higher layer wins where they
differ. The lead takes them from `hq.py profile` (the resolved `skills` of the repo the WP touches, §7). Prompts say
"the stack skills" (plural) and never list the built-in packs as the only options.

## 7. Stack skills — resolution and shape
`repos[].stack` is a lowercase kebab-case name (`nextjs`, `go`, `jvm-gradle`), a non-empty list of such names
(`["typescript", "my-layer"]`), or `other` (alone). The skills a repo's WPs load are resolved in `profile.py`
(`resolve_stack_skills`, used by `hq.py profile` and `hq.py doctor`), as a list ordered base → top:
1. `repos[].stack_skill` if set (a skill name or a list, e.g. `stack-go` or `["stack-typescript:typescript",
   "my-plugin:ui"]`) — replaces everything below
2. else each stack name with its implied bases in front, duplicates dropped. Layering: `react` implies `typescript`,
   `nextjs` implies `react` (so typescript, react, nextjs). Per name:
   - built-in packs: `typescript` → `stack-typescript:typescript`, `react` → `stack-react:react`,
     `nextjs` → `stack-nextjs:nextjs`, `python` → `stack-python:python`
   - any other name `<n>` → project-local skill `stack-<n>` at `.claude/skills/stack-<n>/SKILL.md`
     (drafted by `/agent-hq:new-stack <n> [repo-key]`)
3. `other` → no stack skill (gates and commands live in `.agent-hq/learnings.md`)
Retired names (0.2; `hq.py doctor` fails with the replacement): `nextjs-pnpm` → `nextjs`, `python-uv` → `python`.
`hq.py profile --json` gives `repos[].stack_skills` (list) and `repos[].stack_skill` (top layer only, for 0.2 callers).

A layer skill states the skills it builds on in a `Builds on:` line right under its `#` title and repeats none of
their content; roles load the bases first and the layer wins where it differs.

Every stack skill (pack or project-local) has these `##` sections in this order, so agents can say "read section
Gates": `Coding conventions`, `Testing`, `Gates` (scoped per-WP gates, after-merge gates, handoff gates, forbidden
commands), `Worktree` (create, install, remove), `Dev server` (start with PID, stop only own PID, cache cleanup),
`Pre-PR review round` (optional), `Known pitfalls`, then optionally `Entry points` (where behaviour starts:
routes, CLI, workers). A section that does not apply says so in one line.
Template: `plugins/agent-hq/templates/stack-pack/SKILL.md` (with guidance comments) and
`templates/stack-pack/plugin.json` (for promoting a project skill into a marketplace pack
`plugins/stack-<n>/skills/<n>/`, then `stack_skill = "stack-<n>:<n>"`).

## 8. hq.py CLI (core) — the contract other files may call
```
hq.py [--profile P] [--root WORK_ROOT] new <team> --slug S --title T [--column C] [--waiting Q] [--next N] [--pr KEY#N]
hq.py ... set     <ID> [--column C] [--title T] [--waiting Q] [--next N] [--pr KEY#N]
hq.py ... list    [<team>] [--all | --waiting | --done [N] | --follow-ups]
hq.py ... close   <ID> RESULT                              balance into the archive note, topic to Done
hq.py ... views                                            rewrites board.md, resume.md, Desk.md
hq.py ... migrate [--dry-run]                              once: a work root from before 0.5
hq.py ... log     <team> <ID> TEXT [--stage S] [--blockers N] [--minutes M] [--sid UUID]
hq.py ... metrics <team> <ID> [--pr KEY#N | owner/repo#N] [--write]
hq.py ... commit  <message> [paths...]                     commits work_root (only if work.git); only given/changed-by-session paths
hq.py ... idcheck <repo-path> <base>                       scans diff + commit messages for leaked IDs; exit 1 on hit
hq.py ... profile [--json]                                 prints the resolved profile (for prompts), incl. the
                                                           resolved stack skills per repo, base first (`--json`:
                                                           repos[].stack_skills, stack_skill = top layer, stacks,
                                                           git_root, git_subdir)
hq.py ... doctor                                           setup check, one line each ✓ ok / ! warning / ✗ error;
                                                           exit 1 if any ✗ (profile, work root, work root git, repos,
                                                           stack skills, gh, git user, worktree dir ignored)
```
Older commands, kept until 0.7.0 and used by no prompt: `board`, `next-id`, `resume`, `summary`, `desk`.
Stages for `--stage`: `gates, reviewer, panel, ui-verifier, bot, owner, post-merge`.
Teams: `build`, `office`. Columns match case-insensitively by prefix.
Log lines are written as `- YYYY-MM-DD HH:MM <ID> [stage=<s> blockers=<n> min=<m>] text` — metrics parse the
bracket tags, never free text.

`gates.py`, `loop.py` and `pr_watch.py` have their own CLI; the contract is `docs/reference/loop-cli.md`. `loop.py export`
is the interface of the loop-panel plugin: add keys, do not rename or drop any.

## 9. Hooks
Hook scripts are Python 3 stdlib, read the hook JSON from stdin, and answer per the Claude Code hook protocol
(exit 0 = allow; PreToolUse deny via JSON `{"hookSpecificOutput":{"hookEventName":"PreToolUse",
"permissionDecision":"deny","permissionDecisionReason":"…"}}`; `"ask"` instead of `"deny"` hands the call to the
owner's permission prompt). Overrides by env var with prefix `AGENT_HQ_`
(e.g. `AGENT_HQ_ALLOW_FULL_READ=1`). Each guard has a unit test file that feeds sample JSON.

A hook that enforces a step of the process reads a record or state and never does the work itself (fast, no timeout).

The same scripts run in OpenCode and Codex (`--harness <name>`: an `"ask"` becomes a refusal with an override). Change a hook
only together with `test_harness_live.py`, which runs both against a fake model.

## 10. Versioning
All plugins start at `version: "0.1.0"`. Repo `CHANGELOG.md` lists changes per plugin.

## 11. Documentation
A change is done when its docs are in the same commit range: reference (every profile key, command and hook rule), a
how-to for what a user can now do, `docs/how-to/update.md` for what existing users must do, README and CHANGELOG.
`scripts/ci_check_docs.py` checks that every profile key is in `docs/reference/profile.md` and the template, that README
names the core version, and that relative links resolve.
