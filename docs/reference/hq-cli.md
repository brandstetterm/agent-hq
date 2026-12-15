# hq.py reference

Every command and option of `hq.py`, the bookkeeping script the leads and the archivist use instead of hand-editing
boards, timelogs and the Desk. Back to the [README](../../README.md).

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
  `error: 'X-1' is not a build ID (expected B-NNN)`.
- `<column>`: `Backlog`, `Research`, `Decision`, `Design`, `Ready`, `In Progress`, `Review`, `Done`. Case-insensitive;
  a unique prefix is enough (`rev`, `in progress`, `in-progress`).

**Exit codes:** `0` success; `1` on any error (message on stderr starting with `error:`), on `idcheck` hits and on
`doctor` errors.

**Examples** below are illustrative: paths, dates and SHAs will differ.

## `board`

```text
hq.py board <team> <ID> <column> [--line TEXT] [--slug SLUG]
```

Moves the line `- [<ID>] …` in `<team>/board.md` to `<column>` (inserted right under the heading, newest first). A
line already in that column is updated in place. Duplicates of the same ID are removed. Rewrites `Desk.md` afterwards.

| Option | Meaning |
|--------|---------|
| `--line TEXT` | New line text, with or without the leading `- [<ID>]`. Required when the ID is not on the board yet |
| `--slug SLUG` | Prepended to the line text when creating it; picks one entry when the ID appears with different slugs |

Line format on the board: `- [<ID>] <slug> — <short text> (<PR url optional>)`.

```console
$ hq.py board build B-001 backlog --slug csv-export --line "Add CSV export to the reports page"
created B-001; B-001 -> Backlog
$ hq.py board build B-001 decision
B-001 -> Decision
```

## `next-id`

```text
hq.py next-id <team>
```

Prints the next free topic ID of the team. It scans `board.md`, `timelog.md` and the folders `topics/`, `archive/`
and `inbox/`.

```console
$ hq.py next-id build
B-015
```

## `log`

```text
hq.py log <team> <ID> TEXT... [--stage S] [--blockers N] [--minutes M] [--sid UUID]
```

Appends one timestamped line to `<team>/topics/<ID>-*/timelog.md` (or to `<team>/timelog.md` when the topic folder
does not exist). Tags are written only when given; `metrics` reads only these tags, never the free text.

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

## `summary`

```text
hq.py summary <team> <ID> PHASE RESULT
```

Appends a balance row to the table `| Date | ID | Phase | Result |` in `<team>/timelog.md`. The result gets the
elapsed time since the first logged line and the sum of `min=` tags appended. Used once per finished topic, usually
by the archivist.

```console
$ hq.py summary build B-001 "Done" "draft PR merged, 1 review round"
| 2026-03-04 | B-001 | Done | draft PR merged, 1 review round (elapsed 26h 28m since 2026-03-03 09:12, agent 47m) |
```

## `resume`

```text
hq.py resume <team> [--width N]
```

Prints the open items of the board: every column except Backlog and Done, each line truncated to `--width`
characters (default 140). The leads read this instead of `board.md`.

```console
$ hq.py resume build
Decision:
  [B-001] csv-export — Add CSV export to the reports page
Review:
  [B-002] footer-typo — Fix the footer typo (https://github.com/example-org/web/pull/41)
```

Empty board: `(no open topics)`.

## `desk`

```text
hq.py desk
```

Rewrites `<work_root>/Desk.md` from the Decision and Review columns of both boards, with a link to each topic's main
note. `board` does this automatically; call `desk` after manual board edits.

```console
$ hq.py desk
-> /home/alex/shop/notes/work/Desk.md
```

Resulting `Desk.md`:

```markdown
# Desk

Waiting on Alex, generated from the boards (2026-03-03 10:05). Do not edit by hand.

## Decision needed (1)

- **build** [B-001] csv-export — Add CSV export to the reports page · [design](build/topics/B-001-csv-export/design.md)

## Review / approval (0)

- nothing
```

## `metrics`

```text
hq.py metrics <team> <ID> [--pr KEY#N | owner/repo#N | PR-URL] [--write]
```

Prints a metrics block for one topic:

- blockers and rounds per stage (from the `log` tags only), review rounds (reviewer + panel + ui-verifier + bot),
  agent time (sum of `min=`), the topic's balance rows;
- with a PR (via `--pr`, or the PR URL on the topic's board line): PR created → merged time, lines split into prod,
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
with `--only`, so files another session staged stay out. Never `git add -A`.

```console
$ hq.py commit "B-001: decision — waiting for answers"
committed 4 file(s) as 3f2a9c1
```

Other outputs: `nothing to commit`, `skipped: [work] git is false`, `skipped: <root> is not inside a git repository`.
A path outside the work root is an error.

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

A repo with `stack = "other"` shows `skills — (gates in learnings.md)`; a list shows as `stack typescript, my-layer`;
a legacy alias shows as written (`stack nextjs-pnpm · skills stack-typescript:typescript, stack-react:react, stack-nextjs:nextjs`). A subproject line looks like:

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
| Work root | missing, not writable, or `Desk.md`, `build/board.md`, `office/board.md` missing | — |
| Work root git (`[work] git = true`) | the work root is not inside a git work tree, or the repo it is in ignores it (`git check-ignore`; hint: `git init -b main` in the work root for an own notes repo, or un-ignore it to track the notes in the product repo) | — |
| Repos | none in the profile | — |
| Per repo: path | path missing or not inside any git work tree; `base` exists neither locally nor as `origin/<base>` in the checkout the path belongs to | — |
| Per repo: stack skills (one line each) | project-local `stack-<n>` whose `.claude/skills/stack-<n>/SKILL.md` is missing (hint: `/agent-hq:new-stack <n> <key>`) | plugin skill not installed for this project (hint: the `claude plugin install` command); `stack = "other"` ("gates must be in .agent-hq/learnings.md"); a legacy alias `nextjs-pnpm` / `python-uv` (names the replacement, removed in 0.5.0) |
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
| `<work_root>/<team>/board.md` | `board` |
| `<work_root>/Desk.md` | `board`, `desk` |
| `<work_root>/<team>/topics/<ID>-<slug>/timelog.md` | `log` |
| `<work_root>/<team>/timelog.md` | `summary` (and `log` when no topic folder exists) |
| `<work_root>/<team>/topics/<ID>-<slug>/metrics.md` or `archive/<ID>-<slug>.md` | `metrics --write` |
