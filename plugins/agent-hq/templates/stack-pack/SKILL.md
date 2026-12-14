---
name: stack-<name>
description: Stack skill for agent-hq roles in <name> repos (<language / framework / package manager / test runner>) — coding conventions, testing, scoped gates, worktree setup, dev-server hygiene and known pitfalls. Loaded by agent-hq roles (implementer, test-writer, reviewer, ui-verifier, pr-shepherd, archivist) when their brief names it, for repos whose profile entry has `stack = "<name>"`.
---

<!--
Stack skill template (agent-hq). Keep the seven `##` headings exactly as they are and in this order: agent briefs
say "read section Gates" and rely on them. A section that does not apply says so in one line.
Write commands, not prose. Every command you could not confirm from a config file, CI workflow or the repo's docs
gets an HTML comment marker with the word "unverified" until someone has run it once. Delete these guidance
comments when done.
Project-local location: `.claude/skills/stack-<name>/SKILL.md` (frontmatter `name: stack-<name>`). Promoted to a
marketplace pack it moves to `plugins/stack-<name>/skills/<name>/SKILL.md` with `name: <name>` and the template
plugin.json next to this file; the profile then sets `stack_skill = "stack-<name>:<name>"`.
Layers: a skill that extends another (a framework on a language, e.g. a UI layer on TypeScript) states its bases in
the "Builds on:" line under the title and repeats none of their content. The profile lists base and layer
(`stack = ["typescript", "<name>"]`); `hq.py profile` resolves them base first.
-->

# Stack: <language + package manager + test runner>

Builds on: <none | base skills this layer extends, e.g. `stack-typescript:typescript`>. Roles load the base skills
first; this skill only adds what the layer changes, and wins where it differs from a base.

Agent-hq roles load this skill when their brief names it. Read the sections your role needs. **The repo's own rule files
(profile `repos[].rules`, e.g. `CLAUDE.md`) win** where they are more specific or differ.
Placeholders: `<wt>` = the work-package work dir (the worktree, or `<worktree>/<git_subdir>` when the repo is a
subproject folder of a checkout; `hq.py profile --json`), `<git root>` = the checkout the repo lives in,
`<base>` = the base branch from the brief, `<port>` = the port from the brief.

## Coding conventions
<!--
Rules an implementer and reviewer apply to every diff in this stack, beyond what the linter enforces:
type strictness and escape hatches that are banned; import/module layout; the one data-access / state / error-handling
pattern the repo already uses (never introduce a second); reuse before writing; validation at API boundaries;
how config and feature flags are read; user-visible errors; accessibility (UI stacks). Short bullets, each a rule.
-->

## Testing
<!--
Test runner and libraries; where test files live (mirrored or co-located) and how they are named; shared helpers,
fixtures and mocks to reuse; what to mock (boundaries, own children) and what never (the UI/framework library);
async/time handling; "every new source file with behavior gets a test file"; how to run ONLY the touched tests;
how failing-first tests are handed over when a pre-commit hook would block them (staged, not committed).
-->

## Gates
<!--
Exact commands in fenced blocks, run inside <wt>:
**Per-WP gates (scoped):** typecheck, lint and format check on changed files, tests for changed files.
**After merging the base branch:** reinstall from the lockfile, any repo-wide lint that merges require, "verify on
origin/<base> before calling a failure pre-existing".
**Handoff gates (once before the first push):** broader checks of the affected area (package tests, migrations,
build) that are too slow per WP.
**Forbidden:** repo-wide test/coverage/format scripts, directory-wide test runs, bypassing hooks.
-->

## Worktree
<!--
**Create** (lead): disk-space check, `git -C <git root> fetch origin`,
`git -C <git root> worktree add <worktree.dir>/<ID>-wp<NN> -b <feat|fix>/<slug> <base>`, dependency install in
`<wt>` from the lockfile (separate dependency folder per worktree, never symlinked), copy profile `worktree.copy_files`.
**Remove** (archivist): stop own servers by PID, `git -C <git root> worktree remove <path>`; uncommitted changes → blocked.
-->

## Dev server
<!--
Start command with port and log file that prints the PID (`… > "${TMPDIR:-/tmp}/dev-<port>.log" 2>&1 & echo $!`);
env from profile `[devserver.env.<repo key>]`; auth redirect / port caveats; stop only your own PID, never broad
process kills, never `devserver.protected_ports`; cache folders to delete after removing temporary pages.
UI stacks: how the lead prepares a UI-check worktree (mock auth, local flag patches, never committed).
Libraries / CLIs without a server: say "No dev server in this stack." in one line.
-->

## Pre-PR review round
<!--
Optional. Only if the profile sets `review.pre_pr_round = true` or learnings ask for it: which independent
read-only passes run before the first push (e.g. fresh-eyes diff audit, performance/resources audit, beta tester
against the local server). Otherwise one line: "Not used for this stack."
-->

## Known pitfalls
<!--
Stack traps that cost a round before: tools that need source vs. test paths, caches that survive deletions,
hooks that reformat merged code, env/config guard tests, port collisions, low disk space, version mismatches
between local and CI. One bullet each: symptom → what to do.
-->
