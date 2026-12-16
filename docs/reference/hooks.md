# Hooks reference

Each guardrail hook rule: what it blocks, when it applies, the gist of its deny message and its override. Back to the
[README](../../README.md).

## How the guards work

- Both guards are `PreToolUse` command hooks written in Python 3 standard library (the core also has a
  [Stop hook](#stop-hook-agent-hq-hooksloop_stoppy)). They read the hook JSON on stdin
  and either stay silent (allow) or print a deny decision (the core guard's rule (e) prints an ask decision: Claude
  Code then shows you a permission prompt). The deny reason starts with `agent-hq guard:` or
  `stack-typescript guard:` and tells the agent what to do instead.
- They apply to the main session and to every subagent, in every project where the plugin is enabled.
- **Only commands count, not text.** A rule matches a word only in command position: at the start of a command or
  after `;`, `&&`, `||`, `|`, `$(` or a backtick, after leading `VAR=value` assignments and wrappers such as `sudo`,
  `env`, `nohup`, `xargs`. Quoted strings and heredoc bodies are ignored, so a commit message may mention `pkill` or
  `--no-verify`.
- **Fail open.** Malformed input or an internal error never blocks a tool call.
- **Overrides** are env variables with the prefix `AGENT_HQ_`. Set them in the session environment or write
  `AGENT_HQ_…=1` into the command itself. Use them only when you, the owner, explicitly want the blocked action; the
  agents are told never to set them on their own.

## Core guard (`agent-hq`, `hooks/guard.py`)

Matcher: `Bash|Read`.

| Rule | Blocks | Applies | Deny message (gist) | Override |
|------|--------|---------|---------------------|----------|
| (a) hook bypass | `git commit --no-verify`, `git commit -n`, `git push --no-verify` | always | Do not bypass git hooks; fix what the hook reports (reinstall dependencies, format your own files) and commit again | none |
| (a) merge | `gh pr merge` | always | Merging is the owner's decision; report the PR as ready for their review | none |
| (a) ready | `gh pr ready` (`gh pr ready --undo` passes) | always | PRs stay draft until the owner releases them; report the link and state | none |
| (b) broad kills | `pkill`, `killall` | always | It also kills processes you did not start, such as the owner's dev server; `kill <pid>` with the PID you recorded | none |
| (b) client PIDs | `lsof -t…` (`-t`, `-ti`, `-ti:3000` …) without `-sTCP:LISTEN` | always | Without `-sTCP:LISTEN` it also returns clients such as browsers; use `lsof -ti tcp:<port> -sTCP:LISTEN` | none |
| (c) read brake | `Read` of a text file longer than `[guardrails] read_max_lines` without `offset`/`limit`; `cat <file>` of such a file without a pipe or redirect | only with a profile, and only inside a subagent whose type is in `[guardrails] read_only_roles` (as `role` or `plugin:role`) | The file stays in context for every later turn; Grep first, then Read with offset/limit (or `sed -n`, `head`), or ask an `Explore` subagent | `AGENT_HQ_ALLOW_FULL_READ=1` |
| (d) bot-round cap | `git push` (also `git -C <dir> push`, `cd <dir> && git push`) when `git config branch.<branch>.botRound` is above `[review] max_rounds` | always; the cap is 3 without a profile | The branch is past the bot-review round cap; stop fixing bot findings and report what is left to the owner | `AGENT_HQ_ALLOW_BOT_ROUND=1` |
| (e) API writes ask | `gh api` calls that write: `-X`/`--method` `POST`, `PUT`, `PATCH`, `DELETE` in any position and form (`-X POST`, `-XPOST`, `--method=POST`, after the path too), or `-f`/`-F`/`--field`/`--raw-field`/`--input` (implicit POST) without an explicit `GET`/`HEAD`. A quoted method or endpoint counts as a write | always; endpoints that start with a path prefix in `[external_effects] api_allow` pass | Asks (does not deny): `gh api <METHOD> to <endpoint>` writes to another system and runs only with the owner's yes; add the path prefix to `api_allow` to allow it for good | `api_allow` |
| (f) push gate | `git push` and `gh pr create` unless the gate record is green for the last commit; the first push of a branch also needs the handoff gates | only with a profile that has `[[gates]]` for the repo. Pushes of the repo's base branch, `--tags`, `--delete` and `--dry-run` pass | Why the record does not count, and the exact `gates.py run` command to run first | `AGENT_HQ_ALLOW_UNGATED_PUSH=1`; `[loop] enforce = "warn"` shows a notice instead, `"off"` disables it |

Notes:

- **Push gate:** the hook only reads the record, it never runs gates itself. It knows `cd <dir> &&`, `git -C <dir>` and
  variables set in the same command; a push it cannot locate passes. Decisions are logged in
  `.agent-hq/.state/push-gate.jsonl`. See [Add a gate](../how-to/add-a-gate.md).
- **Read brake exemptions:** images, PDFs, SVGs and notebooks are never braked. The main session (the lead) is never
  braked; it has no agent type. Default roles: `researcher`, `reviewer`, `expert`, `pr-reviewer`,
  `governance-analyst`, `Explore`. Add your own read-only roles to the list (see [Add a role](../how-to/add-a-role.md)).
- **Bot-round counter:** the `pr-shepherd` sets `git config branch.<branch>.botRound <n>` before the fix push of
  round n. To allow more rounds for one branch after you agreed, either push with the override or reset the counter
  (`git config --unset branch.<branch>.botRound`).
- **Invalid profile:** the guard ignores it (with a note on stderr) and applies only (a), (b), (d) with the
  default cap and (e) with an empty allow-list.
- **API writes:** `permissions.ask` patterns such as `Bash(gh api -X POST *)` match only that exact word order, so
  `gh api repos/o/r/issues -X POST` or `gh api … -f title=x` slip past them. Rule (e) closes that gap; GraphQL
  (`gh api graphql -f query=…`) counts as a write too, since a query and a mutation look the same. Mentions in
  quoted text or heredoc bodies (a commit message) never match.

## Stop hook (`agent-hq`, `hooks/loop_stop.py`)

Event: `Stop`. Holds a turn once when a topic this session moved last is in the middle of a step (not at the decision
round, the draft PR or the end) and the final message names no stop line (`USER INPUT REQUIRED`, `REVIEW READY`,
`WORKING`). The reason names the topics and their next steps. The second attempt to stop always passes. Sessions
without topics in the loop never notice it. `[loop] enforce = "warn"` shows you a notice instead, `"off"` disables it.

## The same hooks in OpenCode and Codex

`hq.py harness install` connects `guard.py`, the guards of your stack packs and `loop_stop.py` there. Differences:

| | OpenCode | Codex |
|---|---|---|
| Connected by | `.opencode/plugins/agent-hq.js` | `.codex/hooks.json`, runs only after you trusted it with `/hooks` |
| Rule (e), API writes | refused; after your yes the lead repeats it with `AGENT_HQ_ALLOW_API_WRITE=1` | same |
| Rule (c), read brake | reads and `cat` | `cat` only, Codex has no read tool |
| Stop hook | sends the session on with a new message; not in `opencode run`, which exits first | as in Claude Code |

## Stack guard (`stack-typescript`, `hooks/guard_typescript.py`)

Matcher: `Bash`. Installed with the `stack-typescript` plugin (so also for React and Next.js repos, which install it
as their base). `<pm>` is any of pnpm, npm, yarn, bun.

| Blocks | Deny message (gist) | Override |
|--------|---------------------|----------|
| Test or coverage scripts without a file argument: `<pm> test`, `<pm> run test`, `<pm> coverage`, `<pm> run test:unit`, `npm t`, `bun test` | Runs the full suite; run Vitest/Jest on your changed files only (e.g. `vitest related --run <files>`, `jest --findRelatedTests <files>`) | `AGENT_HQ_ALLOW_FULL_SUITE=1` |
| Vitest, Jest or test scripts on a whole test directory (`.`, `src`, `app`, `tests`, `tests/unit`, `tests/unit/<area>`, `tests/integration[/<area>]`, `tests/e2e`) | Runs a whole test directory; scope it to your files | `AGENT_HQ_ALLOW_FULL_SUITE=1` |
| Argument-less `vitest`, `vitest run`, `vitest related --run`, `jest`, `jest --coverage` (bare or via `pnpm exec`, `pnpm dlx`, `npx`, `npm exec`, `yarn`, `yarn dlx`, `bunx`, `bun x`) | Runs the full suite; scope it | `AGENT_HQ_ALLOW_FULL_SUITE=1` |
| Repo-wide formatting or fixing: the `format` script, `prettier --write .`, `biome format\|check\|lint --write` on `.` or without files, `eslint --fix .` | Rewrites files you did not touch; format your files only | `AGENT_HQ_ALLOW_FULL_SUITE=1` |

Allowed: `vitest related --run <files>`, `vitest run <test files>`, `jest --findRelatedTests <files>`,
`jest <test files>`, `--changed` / `--onlyChanged` / `--changedSince`, `prettier --write <files>`.

**Scope:** the guard acts only when the folder the command runs in (the hook's working directory, adjusted by a
leading `cd <dir> &&` or a package manager's `-C` / `--dir` / `--prefix` / `--cwd <dir>`) lies inside a `[[repos]]`
entry whose `stack` contains `typescript`, `react` or `nextjs`, or whose `stack_skill`
names a `stack-typescript`, `stack-react` or `stack-nextjs` skill. Without a profile it acts when that folder, or a
parent up to the git root, has a JavaScript lockfile (`pnpm-lock.yaml`, `package-lock.json`, `yarn.lock`, `bun.lock`,
`bun.lockb`). In other repos of the same project nothing is blocked.

## Settings that are not hooks

`/agent-hq:init` also merges `Bash(<cmd> *)` for every entry of `[external_effects] ask` into `permissions.ask` of the
project's `.claude/settings.json`. That is a permission prompt, not a hook: Claude Code asks you before such a command
runs, in every session of the project. Those patterns match by word order only; the guard's rule (e) also catches
the other forms of `gh api` writes. See [Customize for a project](../how-to/customize-for-a-project.md).

## Writing your own guard

A stack pack can ship its own guard the same way `stack-typescript` does. Recipe:
[Add a stack → Optional: a guard hook](../how-to/add-a-stack.md#optional-a-guard-hook).
