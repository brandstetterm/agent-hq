# hq.py reference

Every command and option of `hq.py`, the script with which the leads and the archivist keep the state of the
topics. Back to the [README](../../README.md).

## Calling it

`hq.py` ships in the core plugin at `scripts/hq.py`. Inside skills and agents it is called as
`python3 ${CLAUDE_PLUGIN_ROOT}/scripts/hq.py …`; Claude Code fills in the plugin path there. From your own shell, use
the path of your installed copy or of a local clone of this repo:

```bash
python3 <path to agent-hq>/plugins/agent-hq/scripts/hq.py <command> …
```

Requirements: Python ≥ 3.9, standard library only. `metrics` also calls `gh` (read-only); `commit`, `idcheck` and
`doctor` call `git`.

## Global options

Put them before the command.

| Option | Meaning |
|--------|---------|
| `--profile PATH` | Profile file. Default: env `AGENT_HQ_PROFILE`, else `.agent-hq/profile.toml` found upwards from the current folder |
| `--root PATH` | Work root override. Default: `[work] root` of the profile. With `--root` and no profile, built-in defaults apply (ID prefixes `B`/`O`, no repos) |

**Arguments used below**

- `<team>`: `build` or `office`.
- `<ID>`: a topic ID with the team's prefix from `[ids]`, e.g. `B-014`. Anything else fails with
  `error: 'X-1' is not a topic ID (expected B-NNN or O-NNN)`.
- `<column>`: `Backlog`, `Research`, `Decision`, `Design`, `Ready`, `In Progress`, `Review`, `Done`. Case-insensitive;
  a unique prefix is enough (`rev`, `in progress`, `in-progress`).

**Exit codes:** `0` success; `1` on any error (message on stderr starting with `error:`), on `idcheck` hits and on
`doctor` errors.

**Examples** below are illustrative: paths, dates and SHAs will differ.

## Where a topic stands

Each topic has one file that says where it stands, `<team>/topics/<ID>-<slug>/status.md`:

```markdown
---
id: B-014
title: CSV export for orders
column: Review
flow: feature
step: pr
waiting: "Use ; or , as separator?"
next: Work in the review notes
prs: ["web#512"]
updated: 2026-03-04 11:40
---

Optional handover for the next session, up to 15 lines.
```

| Field | Meaning | Set by |
|-------|---------|--------|
| `column` | Place on the board | `loop.py step` in the build loop, else `set --column` |
| `flow`, `step` | Place in the [loop](../explanation/the-loop.md); empty outside it | `loop.py` |
| `waiting` | Open question to the owner. Puts the topic on the Desk | `set --waiting`; cleared when the loop leaves a step of the owner |
| `next` | Next step, one line | `set --next` |
| `prs` | Pull requests | `set --pr` |

You may correct the file by hand, also in an editor that shows the frontmatter as properties; then run `hq.py views`.
Unknown keys and the text below stay as they are.

`board.md`, `resume.md` and `Desk.md` are **generated** from these files and the archive on every change. Edits there are
lost, and git ignores them, so parallel sessions never conflict in them.

## `new`

```text
hq.py new <team> --slug SLUG --title TEXT [--column C] [--waiting TEXT] [--next TEXT] [--pr KEY#N …]
```

Creates a topic with the next free ID: folder plus `status.md`, column Backlog unless `--column` says otherwise. Two
sessions calling it at the same moment get different IDs. On two computers that sync later the same ID can occur twice;
`doctor` reports it.

```console
$ hq.py new build --slug csv-export --title "CSV export for orders"
B-014 -> /home/alex/shop/notes/work/build/topics/B-014-csv-export
```

## `set`

```text
hq.py set <ID> [--column C] [--title TEXT] [--waiting TEXT] [--next TEXT] [--pr KEY#N …]
```

Changes the named fields only. `--waiting ""` clears the question, `--pr` adds to the list. If another session changed
the topic in the last 30 minutes, a warning says so; the change is made all the same.

```console
$ hq.py set B-014 --waiting "Use ; or , as separator?"
B-014: waiting = Use ; or , as separator?
```

## `list`

```text
hq.py list [<team>] [--all | --waiting | --done [N] | --follow-ups] [--width N]
```

| Option | Shows |
|--------|-------|
| (none) | Open topics by column, newest change first, with question, next step and PRs |
| `--all` | The same with the backlog |
| `--waiting` | Only what waits on the owner: an open question, or column Decision or Review |
| `--done [N]` | The last `N` (20) finished topics with date, result, elapsed and agent time |
| `--follow-ups` | Unchecked `- [ ]` lines under `## Follow-ups` in the archive notes |
| `--width N` | Cuts lines after `N` characters (200) |

```console
$ hq.py list build
Review:
  [B-014] csv-export — CSV export for orders · web#512
    waiting: Use ; or , as separator?
    next: Work in the review notes
Also: 3 in the backlog (--all) · 1 open follow-ups (--follow-ups)
```

## `close`

```text
hq.py close <ID> RESULT
```

Run it when the archive note `<team>/archive/<ID>-<slug>.md` is written and the topic folder still exists. It adds
`closed`, `result`, `started`, `elapsed`, `agent` and `prs` to the note's frontmatter and moves the topic to Done. The
archivist calls it.

```console
$ hq.py close B-014 "Merged, 1 review round"
B-014 closed: Merged, 1 review round · elapsed 26h 28m · agent 47m
```

Open ends go into the note as a checklist. They show in `resume.md` until the box is checked:

```markdown
## Follow-ups
- [ ] After the next production release: check the export for timeouts
```

## `views`

```text
hq.py views
```

Rewrites `board.md`, `resume.md` of both teams and `Desk.md`. Needed only after a fresh clone or a correction by hand.
With `[work] git = true` it also keeps the three out of git through the work root's `.gitignore`.

The Desk lists topics with a question or in Decision first, then those in Review:

```markdown
# Desk

## Decision needed (1)

- **build** [B-014] csv-export — CSV export for orders — **Use ; or , as separator?** · [web#512](https://github.com/example-org/web/pull/512) · [design](build/topics/B-014-csv-export/design.md)

## Review / approval (0)

- nothing
```

## `migrate`

```text
hq.py migrate [--dry-run]
```

Once, for a work root from before 0.5: creates a `status.md` for each open board line and lists contradictions. Deletes
nothing. Steps: [Update](../how-to/update.md#04--05-one-status-file-per-topic). Until then every command that reads or
writes topics stops with a message and changes nothing.

## `log`

```text
hq.py log <team> <ID> TEXT... [--stage S] [--blockers N] [--minutes M] [--sid UUID]
```

Appends one timestamped line to `<team>/topics/<ID>-*/timelog.md`, or for an archived topic to `## Log` in its archive
note. Tags are written only when given; `metrics` reads only these tags, never the free text.

| Option | Meaning |
|--------|---------|
| `--stage S` | Where a result was found: `gates`, `reviewer`, `panel`, `ui-verifier`, `bot`, `owner`, `post-merge` |
| `--blockers N` | Blockers found at that stage (≥ 0) |
| `--minutes M` | Agent minutes spent (≥ 0, decimals allowed) |
| `--sid UUID` | Session UUID or prefix, for tracing a line back to a transcript |

Written format: `- YYYY-MM-DD HH:MM <ID> [stage=<s> blockers=<n> min=<m>] text`.

```console
$ hq.py log build B-001 "WP-01 review round 1: missing test for empty report" --stage reviewer --blockers 1 --minutes 4
-> /home/alex/shop/notes/work/build/topics/B-001-csv-export/timelog.md
```

## `metrics`

```text
hq.py metrics <team> <ID> [--pr KEY#N | owner/repo#N | PR-URL] [--write]
```

Prints a metrics block for one topic:

- blockers and rounds per stage (from the `log` tags only), review rounds (reviewer + panel + ui-verifier + bot),
  agent time (sum of `min=`);
- with a PR (via `--pr`, else the last one in the topic's `prs`): PR created → merged time, lines split into prod,
  test and docs, the test:prod ratio, and the change-failure signal: fix or revert PRs merged within 14 days that
  touch the same prod files.

`KEY#N` resolves `KEY` through `[[repos]] key` (then `github`), else through `[github] org`. GitHub access is
read-only via `gh`; if it fails, the block says `PR metrics unavailable: …` and the rest is still printed.

| Option | Meaning |
|--------|---------|
| `--pr SPEC` | `web#512`, `example-org/web#512` or `https://github.com/example-org/web/pull/512` |
| `--write` | Also store the block: in `topics/<ID>-*/metrics.md`, or as section `## Metrics` in `archive/<ID>-*.md` once the topic is archived |

```console
$ hq.py metrics build B-001 --pr web#512
## Metrics B-001

_Generated 2026-03-05 09:00 by `hq.py metrics` · source: `build/topics/B-001-csv-export/timelog.md` (9 entries, 6 with a stage tag)_

| Stage | Blockers | Rounds |
|---|---|---|
| gates | 1 | 2 |
| reviewer | 1 | 2 |
| panel | 0 | 0 |
| ui-verifier | 0 | 1 |
| bot | 0 | 1 |
| owner | 0 | 0 |
| post-merge | 0 | 0 |

- Blockers total: 2 · review rounds (reviewer+panel+ui-verifier+bot): 4
- Agent time from `min=` tags: 47m
- First/last entry: 2026-03-03 09:12 -> 2026-03-04 11:40
- PR: [example-org/web#512](https://github.com/example-org/web/pull/512) — Add CSV export to the reports page
- PR created -> merged: 20.3 h (2026-03-03T15:02Z -> 2026-03-04T11:20Z)
- Lines total: +415/-12 in 7 files
  - Prod: +184/-12 (3 files)
  - Test: +231/-0 (4 files)
  - Docs: +0/-0 (0 files)
  - Test:prod (additions) = 1.26
- Change-failure signal (14 days after merge, window open until 2026-03-18): no fix/revert PRs on the same prod files
```

Test files are recognized by common layouts (`tests/`, `__tests__/`, `*.test.ts`, `test_*.py`, `conftest.py` …);
docs by `.md`/`.mdx`/`.rst`/`.txt`/`.adoc` and `docs/`. Everything else counts as prod.

## `commit`

```text
hq.py commit <message> [paths...]
```

Commits work-root changes, if `[work] git` is `true` and the work root lies inside a git repository. It stages only
the given paths (relative to the work root, or absolute inside it; a folder stands for the changed files below it),
or without paths, the files below the work root that differ from HEAD (including new and deleted files). It commits
with `--only`, so files another session staged stay out. Never `git add -A`. If another session holds git's lock, it
tries again for some seconds. Generated files that git still tracks from before 0.5 leave git with the first commit.

```console
$ hq.py commit "B-001: decision — waiting for answers"
committed 4 file(s) as 3f2a9c1
```

Other outputs: `nothing to commit`, `skipped: [work] git is false`, `skipped: <root> is not inside a git repository`.
A path outside the work root is an error.

## `harness`

```bash
hq.py harness install [opencode] [codex] [--dry-run]
hq.py harness check
hq.py harness remove [opencode] [codex]
```

Writes the skills, roles and hooks of agent-hq into the project in the format of other harnesses
([how-to](../how-to/use-another-harness.md)). `install` without a name refreshes what is installed; run it after every
update of agent-hq and after changes to `[harness.<name>]`, `[[repos]]` or `[kb]`. `remove` without a name removes all.

| Path | For |
|---|---|
| `.agents/skills/<plugin>-<skill>/` | both |
| `.opencode/agents/agent-hq-<role>.md`, `.opencode/plugins/agent-hq.js` | OpenCode |
| `.codex/agents/agent-hq-<role>.toml`, `.codex/hooks.json` | Codex |

The files hold absolute paths, so they are local to the machine and listed in `.git/info/exclude`. A file agent-hq did not
write, or that was edited since, is left alone and named with `!` (exit 1). `check` exits 1 when something is out of date.

## `idcheck`

```text
hq.py idcheck <repo-path | repo-key> <base>
```

Scans the added lines of `git diff <base>...HEAD` and the messages of `git log <base>..HEAD` for process wording that
must not reach a product repo: topic IDs with your `[ids]` prefixes, `WP-NN`, `D-NNN`/`R-NNN`, "ledger #",
"design rev N", "review round", "decision round". The lead runs it in every work-package worktree before the first
push.

```console
$ hq.py idcheck .worktrees/B-001-wp01 origin/main
2 leaked process ID(s)/wording — remove them before pushing (commit messages: new commit or ask the owner; no history rewrite without approval):
diff src/export/csv.ts:1: 'B-001' in: // B-001 export
commit 6d69bd7: 'WP-01' in: feat: csv export (WP-01)
```

Exit code `1` on hits, `0` with `idcheck: clean`.

## `profile`

```text
hq.py profile [--json]
```

Prints the resolved profile, including all resolved stack skills per repo, base first (layers and legacy aliases
expanded). A repo path inside a checkout shows `subproject <subdir> of <checkout>`, a path outside git
`not in a git repo`. `--json` prints every key with defaults filled in, per repo `stack_skills` (list, base first),
`stacks` (expanded stack names), `stack_skill` (the top layer only, kept for 0.2 callers; `null` for `other`),
`git_root` and `git_subdir` (both `null` outside git), and a `_resolved` block (profile path, project root, work root,
absolute repo paths, leak pattern). Unlike the other commands, `profile` always needs a profile file.

```console
$ hq.py profile
profile:        /home/alex/shop/.agent-hq/profile.toml
project:        shop — Customer-facing web shop, ~50k users
owner:          Alex (chat en, PR en)
work root:      /home/alex/shop/notes/work (git commits: on)
ids:            build=B, office=O
github org:     example-org
repo web       /home/alex/shop/web · example-org/web · base main · stack nextjs · skills stack-typescript:typescript, stack-react:react, stack-nextjs:nextjs
repo api       /home/alex/shop/api · example-org/api · base main · stack go · skills stack-go
worktrees:      /home/alex/shop/.worktrees
protected ports: 3000, 8080
ui check:       on (design source none)
gates:          types [web], mutation [web] (handoff) (report), vet [api] · enforce block
review bots:    Acme Review
review:         max 3 rounds; contract pairs: web:types/api.ts <-> api:internal/http/schema.go
read brake:     400 lines for researcher, reviewer, expert, pr-reviewer, governance-analyst, Explore
limits:         4 parallel agents, restart at 60% context
ask first:      gh pr comment; gh pr review; gh issue create; gh issue comment; gh api -X POST; gh api --method POST
standing ok:    push own draft PR branch; fix pushes to own draft PRs; CI rerun; archive after merge
```

A repo with `stack = "other"` shows `skills — (gates in learnings.md)`; a list shows as `stack typescript, my-layer`.
A subproject line looks like:

```text
repo web       /home/alex/shop/apps/web · subproject apps/web of /home/alex/shop · example-org/shop · base main · stack nextjs · skills stack-typescript:typescript, stack-react:react, stack-nextjs:nextjs
```

## `doctor`

```text
hq.py doctor
```

Checks the setup and prints one line per check: `✓` ok, `!` warning, `✗` error, then a count. Exit code `1` if any
line is `✗`. `/agent-hq:init --check` runs exactly this and reports the result.

| Check | ✗ error | ! warning |
|-------|---------|-----------|
| Profile | not found or invalid | — |
| Work root | missing, not writable, a team folder missing, or `board.md` / `resume.md` from before 0.5 (hint: `hq.py migrate`) | a generated file missing (hint: `hq.py views`) |
| Topics | — | no `status.md`, or one that cannot be read; the ID of an existing topic folder used for another topic too |
| Work root git (`[work] git = true`) | the work root is not inside a git work tree, or the repo it is in ignores it (`git check-ignore`; hint: `git init -b main` in the work root for an own notes repo, or un-ignore it to track the notes in the product repo) | — |
| Repos | none in the profile | — |
| Per repo: path | path missing or not inside any git work tree; `base` exists neither locally nor as `origin/<base>` in the checkout the path belongs to | — |
| Per repo: stack skills (one line each) | project-local `stack-<n>` whose `.claude/skills/stack-<n>/SKILL.md` is missing (hint: `/agent-hq:new-stack <n> <key>`); a stack name that no longer exists, `nextjs-pnpm` / `python-uv` (names the replacement) | plugin skill not installed for this project (hint: the `claude plugin install` command); `stack = "other"` ("gates must be in .agent-hq/learnings.md") |
| Per repo: gates | — | no `[[gates]]` for the repo (pushes are not checked) |
| Gates and loop | `.agent-hq/loop.toml` invalid (names the mistake) | commands left in `[review] extra_gates`; `[loop] enforce = "off"` although gates exist |
| `gh` | — | not on PATH, or `gh auth status` fails |
| `git` | not on PATH | `user.name` / `user.email` not set |
| Worktree dir | — | inside the project's git repo but not ignored (hint: `.git/info/exclude`, local, or `.gitignore`, shared) |

A repo path inside a checkout (a monorepo subproject) is ✓ with `(subproject of <checkout>)`.

A project-local skill also counts as found when it exists as a user skill in `~/.claude/skills/<skill>/SKILL.md`.
Plugin skills (`<plugin>:<skill>`) count as installed when the plugin appears in
`~/.claude/plugins/installed_plugins.json` for this project (or user-wide), or when a folder listed in env
`AGENT_HQ_PLUGIN_DIRS` (separated by `:` on macOS/Linux) is that plugin, or contains it as a subfolder, and has the skill.
Use the env variable when you load plugins from a local clone.

```console
$ hq.py doctor
✓ profile /home/alex/shop/.agent-hq/profile.toml (shop, owner Alex)
✓ work root /home/alex/shop/notes/work
✓ work root /home/alex/shop/notes/work is its own git repository
✓ repo web: /home/alex/shop/web (base main)
✓ repo web: stack nextjs → stack-typescript:typescript (plugin stack-typescript installed)
✓ repo web: stack nextjs → stack-react:react (plugin stack-react installed)
✓ repo web: stack nextjs → stack-nextjs:nextjs (plugin stack-nextjs installed)
✓ repo api: /home/alex/shop/api (base main)
✗ repo api: stack go → stack-go: .claude/skills/stack-go/SKILL.md missing — run /agent-hq:new-stack go api
✓ gh CLI authenticated
✓ git user configured
! worktree dir .worktrees/ is not git-ignored — add '.worktrees/' to /home/alex/shop/.git/info/exclude (local only, recommended) or to /home/alex/shop/.gitignore (shared)
doctor: 1 error(s), 1 warning(s)
```

## Where the files are

| File | Written by |
|------|------------|
| `<work_root>/<team>/topics/<ID>-<slug>/status.md` | `new`, `set`, `close`, `migrate`, `loop.py` |
| `<work_root>/<team>/board.md`, `resume.md`, `<work_root>/Desk.md` | generated by each of these and by `views` |
| `<work_root>/<team>/topics/<ID>-<slug>/timelog.md` | `log` |
| `<work_root>/<team>/archive/<ID>-<slug>.md`, frontmatter | `close` |
| `<work_root>/<team>/topics/<ID>-<slug>/metrics.md` or `archive/<ID>-<slug>.md` | `metrics --write` |

`<team>/timelog.md`, the balance table of versions before 0.5, is not written any more. If it exists, `list --done` still
reads results from it.

## Older commands

They work on the status files until 0.7.0 and print what to use instead:

| Before 0.5 | Now |
|------------|-----|
| `next-id <team>`, then `board … --line` | `new <team> --slug … --title …` |
| `board <team> <ID> <column>` | `set <ID> --column …` |
| `resume <team>` | `list <team>` |
| `summary <team> <ID> PHASE RESULT` | `close <ID> RESULT` |
| `desk` | `views` |
