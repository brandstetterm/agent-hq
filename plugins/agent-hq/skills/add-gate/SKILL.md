---
name: add-gate
description: Adds an own gate (a check every change must pass before it is pushed) to an agent-hq project — turns a wish like "Stryker mutation tests in web, at least 90 %" into a [[gates]] entry in .agent-hq/profile.toml, writes a small script if one command is not enough, tries it on a real change and starts it in report mode. Without an argument it proposes gates for the tools the repos already use. Use when the owner types /agent-hq:add-gate or asks to add, change or tighten a gate, quality check or threshold for the team.
argument-hint: "[what must hold, e.g. \"mutation score of changed code >= 90 % in web\"]"
---

# Add a gate

`gates.py` = `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/gates.py`. A gate is a command that ends with exit code 0 when the
change is fine. Talk to the owner in `chat_language`. Request: `$ARGUMENTS`

## Without a request
Run `gates.py detect`. Show its proposals as a short table (repo, name, command), ask with one question card which to
add, append the chosen blocks to `.agent-hq/profile.toml`, then go on with "Try it" for each.

## 1. Find the command
1. Read the profile (`python3 ${CLAUDE_PLUGIN_ROOT}/scripts/hq.py profile`) and `gates.py list`. The gate exists already →
   change that entry instead of adding a second one.
2. Look in the repo how the check runs today (package scripts, Makefile, CI workflow, tool config) and load the repo's
   stack skills: their section Gates may name a template (e.g. for mutation tests).
3. Tool missing in the repo → say so and ask; installing a dependency is a change to the product and gets its own topic.
4. Decide, and ask only what the request leaves open:
   - `files`: which changes it concerns. `{changed}` = only those files: prefer checking the change over the whole repo.
   - `when`: `wp` if it takes seconds, `handoff` if it takes minutes.
   - `on_fail`: who can fix it (`test-writer` for test quality; default `implementer`).
   - `mode`: **always start with `report`** for a threshold or a new tool. `block` right away only for a check the repo's
     CI already enforces.

## 2. Write it
- One command is enough → only the profile entry.
- It needs logic (parse a report, compare with a threshold, only changed lines) → a script in `.agent-hq/gates/<name>.*`,
  called as `{project}/.agent-hq/gates/<name>.py …`. A template from a stack skill: copy it there. Rules: exit code 0/1,
  a last line `::gate <short result>` (e.g. `::gate 87 % (27/31)`), on red print what to fix and where (≤ 40 lines), no
  network, no change to the worktree, temporary files outside it.
- Append the entry next to the others; keep everything else in the file:
  ```toml
  [[gates]]
  name = "mutation"
  repo = "web"
  files = ["src/**/*.{ts,tsx}", "!**/*.{test,spec}.{ts,tsx}"]
  when = "handoff"
  mode = "report"
  on_fail = "test-writer"
  run = "python3 {project}/.agent-hq/gates/mutation.py --base {base} --min 90 {changed}"
  ```
  The command runs in the repo's folder of the worktree. Placeholders are already quoted for the shell.

## 3. Try it
`gates.py run --only <name> --wt <checkout> --base <ref>` on a real change: an open worktree, or a throwaway worktree of a
recently merged PR with `--base <merge commit>~1` (needs the dependencies installed; remove it afterwards). It writes no
record. Check both ways: a change that must pass, and, where cheap, one that must fail. Note result and duration.
Then `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/hq.py doctor`.

## 4. Report (chat, ≤ 8 lines)
The entry, the trial result with its duration, what happens from now on (`report`: shown, stops nothing), and how it
becomes binding: `mode = "block"` once its results convinced the owner; `/agent-hq:retro` brings the numbers. Do not switch to
`block` yourself.
