---
name: new-stack
description: Drafts a project-local stack skill (.claude/skills/stack-<name>/SKILL.md) for a repo whose stack has no built-in agent-hq pack (e.g. go, rust, jvm-gradle, flutter, node-npm) — inspects the repo read-only, fills the seven stack-skill sections with the commands it finds, marks unconfirmed commands, asks the owner before writing, then sets the repo's stack in the profile and runs hq.py doctor. Use when the owner types /agent-hq:new-stack, when init or the doctor reports a missing stack skill, or a repo has stack "other" and the owner wants proper gates.
argument-hint: "<name> [repo-key]"
---

# New stack skill

Arguments: `$ARGUMENTS` = `<name> [repo-key]`. `<name>` is lowercase kebab-case (`go`, `jvm-gradle`, `node-npm`); no
name → derive one from the detected manifests and confirm it in the question card. Never write into
`${CLAUDE_PLUGIN_ROOT}`. Everything up to step 4 is read-only.

## 1. Pick the repo
Run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/hq.py profile` (no profile → tell the owner to run `/agent-hq:init`, stop).
Repo = the `repo-key` argument; else the only repo with `stack = "<name>"`, `stack = "other"` or an unresolvable skill;
else ask which repo in the question card of step 4.

## 2. Inspect (read only, in the repo path)
- Manifests and lockfiles (`go.mod`, `Cargo.toml`, `pom.xml`, `build.gradle*`, `pubspec.yaml`, `package.json` + lockfile,
  `pyproject.toml`, …): language/tool versions, scripts or tasks, test and lint dependencies.
- Test runner config, lint/format config, type checker config.
- CI workflows (`.github/workflows/*.yml`, other CI files): the exact commands CI runs — the strongest evidence.
- `README*`, `CONTRIBUTING*`, `Makefile`/`justfile`/task runner files: dev, test and run commands.
- Existing `CLAUDE.md`, `AGENTS.md`, `.claude/rules/*` (do not copy them; the skill points to repo rules instead).
- Existing `.claude/skills/stack-<name>/SKILL.md`: if present, you will propose changes, not a new file.
- Does a built-in pack (`typescript`, `react`, `nextjs`, `python`) already cover the base language? Then draft only
  the layer on top of it (see step 5.2) and fill the template's "Builds on:" line.

## 3. Draft
Start from `${CLAUDE_PLUGIN_ROOT}/templates/stack-pack/SKILL.md`. Set frontmatter `name: stack-<name>` and description
"Stack skill for agent-hq roles in <name> repos (<tools>) — …". Fill all seven sections in order (Coding conventions,
Testing, Gates, Worktree, Dev server, Pre-PR review round, Known pitfalls); a section that does not apply says so in one
line. Gates must be scoped to changed files where the tools allow it, and list forbidden repo-wide runs.
Mark every command not confirmed by a config file, CI workflow or the repo's docs with `<!-- unverified -->` at the end
of its line. Remove the template's guidance comments. Keep it compact (aim for ≤ 120 lines), English, no project names.

## 4. Ask the owner (one question card)
Show in the chat: target path, repo, the gate commands per group (per-WP / after merge / handoff / forbidden) and how
many are unverified. Then `AskUserQuestion` (no tool → numbered list): **Write it** (recommended) / **Adjust** (owner
says what) / **Cancel**. Add a second question only if there are unverified commands: "Run each gate command once in
the repo to verify?" — Yes / No (recommended when they are slow). Run them only after a yes, one at a time, read-only
commands only, and drop the marker from each that passes; report failures instead of fixing the repo.

## 5. Write (only after a yes)
1. Write `.claude/skills/stack-<name>/SKILL.md` at the project root. If the file exists, never overwrite it: show a diff
   and ask again.
2. In `.agent-hq/profile.toml` set `stack = "<name>"` in that repo's `[[repos]]` block; change nothing else (edit the
   one line, keep comments and order). Leave `stack_skill` unset (the project-local skill resolves by name).
   A skill that builds on a built-in base (e.g. a framework layer on TypeScript) keeps the base in the profile,
   `stack = ["typescript", "<name>"]`, states the base in its "Builds on:" line and repeats none of the base's
   content; roles load the base first.
3. Run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/hq.py doctor` and report its line for the repo (should be ✓).

## 6. Close (chat, ≤ 8 lines)
Path written, repo, count of unverified commands left, doctor result. Then how to promote it later: copy it into a
marketplace as `plugins/stack-<name>/skills/<name>/SKILL.md` (frontmatter `name: <name>`) with
`${CLAUDE_PLUGIN_ROOT}/templates/stack-pack/plugin.json` as `.claude-plugin/plugin.json`, install it, then set
`stack_skill = "stack-<name>:<name>"` for the repo in the profile.
