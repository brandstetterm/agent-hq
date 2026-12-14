# agent-hq

**Your agent team for Claude Code, installable in any project.** You stay the product owner and answer in chat; a
lead session runs the work through research, decisions, tests-first code, gates, review and a draft PR, with eleven
specialist subagents.

![agent-hq: 1 the core plugin with the workflow, 2 a stack skill for your tech stack (install a pack or create your own), 3 profile and notes in your repo](docs/img/overview.png)

## In 60 seconds

| You type | The team does | You get |
|----------|---------------|---------|
| `/agent-hq:build-lead Add CSV export to the reports page` | Researches the code, asks you 1–4 decisions as question cards, writes failing tests, implements, runs lint/types/tests itself, has an independent reviewer check the diff | A **draft PR** with a "Review focus" card, and the whole trail as Markdown notes in your repo |
| `/agent-hq:office-lead review PR #482` | Reads the PR against your rules and known invariants | A verdict and inline comment drafts — posted only after your "yes" |
| `/agent-hq:retro` | Reads metrics and the corrections you had to repeat | Up to five process changes for you to approve |

Nothing leaves your machine without your explicit yes: no comments, no issues, no merges. The only standing
approvals are pushing the team's own draft-PR branch and re-running CI.

## What do you want to do?

| Goal | Start here |
|------|------------|
| Build a feature or fix a bug | [`/agent-hq:build-lead <task>`](#how-a-task-runs) |
| Review a colleague's PR, draft an issue, check CI health | `/agent-hq:office-lead <task>` |
| Set agent-hq up in a project | [Quickstart](#quickstart) |
| Use a tech stack that has no pack yet | [Add a stack](docs/how-to/add-a-stack.md) — or run `/agent-hq:new-stack` |
| Keep long-term product knowledge next to the code | [kb-vault](docs/how-to/use-kb-vault.md) |
| Understand why it works this way | [Explanation](docs/explanation/why-agent-hq.md) |

## Quickstart

Requirements: Claude Code, `git`, `gh` (logged in), Python ≥ 3.9. 

```bash
# 1 · once per machine
claude plugin marketplace add brandstetterm/agent-hq

# 2 · in your project root: core + the packs your repos need
claude plugin install agent-hq@agent-hq --scope project
claude plugin install stack-nextjs-pnpm@agent-hq --scope project    # and/or stack-python-uv
```

```text
# 3 · inside Claude Code, in the project
/agent-hq:init
```

`init` detects your repos and stacks, asks three questions (your name, chat language, where notes live) and writes
the files below. It never overwrites anything and is safe to re-run.

```text
# 4 · check
/agent-hq:init --check        ✓ profile valid · ✓ work root writable · ✓ stack skills installed for web, api
```

Then give the team its first task: `/agent-hq:build-lead fast: fix the typo in the footer`.

## How a task runs

![You chat with the lead; the lead delegates one work package at a time to the build or office team](docs/img/team.png)

The **lead** is your Claude session after `/agent-hq:build-lead`. It never writes product code. It cuts the work into
work packages (one subagent, one job, its own files), runs the deterministic gates itself and keeps the notes. It
stops at exactly two places: when it needs a **decision** from you and when a **draft PR is ready**. `fast:` skips
research and decisions for small, clear jobs; gates and review always run.

![The build loop: twelve steps by lead, subagents and you](docs/img/build-loop.png)

<details>
<summary><b>Example session</b> (illustrative, shortened)</summary>

```text
you   /agent-hq:build-lead Add CSV export to the reports page

lead  B-014 created. Researcher is reading the reports module and the export utilities.
      Expert panel (UX, architect): two open points.

      ┌ Decision 1/2 · Which rows does the export contain?
      │ ● All rows of the current filter (recommended) — matches what users see
      │ ○ Only the visible page
      └ Decision 2/2 · Large reports …

      USER INPUT REQUIRED: B-014 decisions

you   (picks the recommendations)

lead  Design rev 2 → 2 work packages. WP-01 test-writer: 6 failing tests.
      WP-01 implementer: green. Gates: types ✓ lint ✓ tests ✓ (scoped, 14 s).
      Reviewer: 1 blocker (missing test for empty report) → fixed, re-review ✓.
      Draft PR opened.

      REVIEW READY: B-014 · github.com/acme/web/pull/512
      Review focus
        utils/export/csv.ts — escaping of commas and quotes in cell values
        ReportsPage.tsx     — export respects the active filter (decision 1)
      Prod +184 / Tests +231 · 1 review round · agent time 23 min
```

</details>

## What gets created in your project

![Every folder and Markdown file init creates; the work folder opens as an Obsidian vault](docs/img/init-files.png)

```text
my-project/
├── .agent-hq/
│   ├── profile.toml        ✎ you   repos, base branches, stacks, gates, ID prefixes, what counts as "external"
│   └── learnings.md        ✎ retro project-only rules, added when you approve them
├── .claude/settings.json   ⚙ init  "ask first" prompts for comments, issues, reviews (merged, never replaced)
├── CLAUDE.md               ⚙ init  a short agent-hq block for every session
└── notes/work/             ⚑ team  the team's working state — plain Markdown, commit it
    ├── README.md                   rules of this folder
    ├── Desk.md             ⚙ hq.py what waits on you right now
    ├── me/tasks.md         ✎ you   drop new tasks here
    ├── build/  office/             one area per team
    │   ├── board.md        ⚙ hq.py Backlog → Research → Decision → Design → Ready → In Progress → Review → Done
    │   ├── resume.md       ⚑ lead  ≤ 30 lines: where a fresh session picks up
    │   ├── timelog.md      ⚙ hq.py one row per finished topic
    │   ├── inbox/                  incoming work, one file each
    │   ├── topics/B-014-csv-export/
    │   │   ├── research.md  design.md  ledger.md  expert-panel.md
    │   │   └── packages/WP-01.md   the brief one subagent works from
    │   └── archive/                finished topics with metrics
    └── .gitignore                  screenshots, logs and exports stay local
```

✎ you edit · ⚑ the team writes · ⚙ generated — don't edit by hand. The work folder is a valid
[Obsidian](https://obsidian.md) vault (plain links, no plugins); any editor works.

### How the team keeps notes

Every step leaves a file, so nothing lives only in a chat. A fresh session continues from `resume.md`, you see what
waits on you in `Desk.md`, and the archive keeps the metrics `/agent-hq:retro` learns from. Subagents write their
result to a file and hand the lead only a short summary (≤ 15 lines), so the lead's context stays small.

| Moment | File | Written by |
|--------|------|------------|
| A task arrives | `board.md` (Backlog), new folder `topics/B-014-…/` from the templates | lead via `hq.py` |
| Research | `research.md`: facts, affected files, risks, open questions | researcher |
| Expert panel | `expert-panel.md`: one perspective per role, with evidence | lead (roles), experts |
| Decision round | decision log in `design.md`: question, options, your answer | lead |
| Design | `design.md` revision, one brief per work package in `packages/WP-01.md` | lead |
| Review | `ledger.md`: every finding with its decision; later rounds never reverse it | lead, from reviewer findings |
| Every step and stop | `timelog.md` (topic and team), `resume.md`, `Desk.md` | lead via `hq.py` |
| Done | `archive/B-014-….md`: decisions, PR links, metrics, follow-ups | archivist |

## The building blocks

| Block | Lives in | What it does at runtime |
|-------|----------|-------------------------|
| **Lead skills** | `plugins/agent-hq/skills/{build,office}-lead` | Turn your session into the team lead when you type the command |
| **Process + contracts** | `plugins/agent-hq/process/` | The rules the lead and every subagent read first: loop, stop points, blocker definition |
| **Roles** (11 subagents) | `plugins/agent-hq/agents/` | Spawned by the lead as `agent-hq:<role>`, one work package each |
| **Templates** | `plugins/agent-hq/templates/` | Research, design, work package, ledger — copied into each topic |
| **`hq.py`** | `plugins/agent-hq/scripts/` | Boards, timelog, Desk, metrics, ID check, scoped commits — so the lead never hand-edits big files |
| **Guardrail hooks** | `plugins/agent-hq/hooks/` | Block `--no-verify`, merge/ready, broad process kills, extra bot rounds, full-file reads by read-only roles |
| **Stack skill** | `plugins/stack-*/` or your project | How to code, test, gate and run one toolchain; named in every brief |
| **Profile** | `.agent-hq/profile.toml` | Everything project-specific; the plugins themselves contain no project facts |
| **kb-vault** (optional) | `plugins/kb-vault/` | Long-term zones and a feature atlas with evidence, invariants and stale tracking |

<details>
<summary><b>The 11 roles</b></summary>

| Role | Phase | Writes code? | Output |
|------|-------|--------------|--------|
| researcher | Research | no | `research.md`: facts, affected files, risks, open questions |
| expert | Panel, panel review | no | One perspective (UX, architect, test user …) with evidence and a rebuttal |
| test-writer | Tests first | tests only | Failing tests along the acceptance criteria |
| implementer | Implement, fix rounds | yes | Green tests, small Conventional Commits |
| reviewer | Review | no | Blockers vs. follow-ups against design, rules and contracts |
| ui-verifier | Review (visible UI) | no | Measured target/actual table, light and dark, with screenshots |
| pr-shepherd | Handoff, CI rounds | fixes only | Draft PR with review focus; one round per CI or bot event |
| archivist | Done | notes only | Archive summary with metrics, worktrees removed |
| pr-reviewer | Office | no | Verdict and inline comment drafts in your voice |
| issue-writer | Office | no | Issue and epic drafts, never filed without your yes |
| governance-analyst | Office | no | CI, dependency and review-flow analysis with a recommendation |

</details>

## Extend it

| You want to … | Extension point | Guide |
|---------------|-----------------|-------|
| Use another tech stack (Go, Java, Flutter …) | A **stack skill** — project-local or as a pack | [Add a stack](docs/how-to/add-a-stack.md) |
| Add rules only this project needs | `.agent-hq/learnings.md` or the profile | [Customize for a project](docs/how-to/customize-for-a-project.md) |
| Add a specialist role | An agent file in your project's `.claude/agents/` | [Add a role](docs/how-to/add-a-role.md) |
| Change the process for everyone | A proposal from `/agent-hq:retro`, then a PR here | [Contributing](CONTRIBUTING.md) |

**A new stack in two minutes:** run `/agent-hq:new-stack go` in the project. It reads your lockfiles, test runner
and CI, drafts `.claude/skills/stack-go/SKILL.md` with the seven required sections (Coding conventions, Testing,
Gates, Worktree, Dev server, Pre-PR review round, Known pitfalls) and sets `stack = "go"` for that repo in the
profile. When a second project needs it, move it into this repo as `plugins/stack-go`.

## When something goes wrong

| Symptom | Fix |
|---------|-----|
| "No profile found" | Run `/agent-hq:init` in the project root (the folder you start Claude in) |
| A brief names a stack skill that isn't installed | `claude plugin install stack-<name>@agent-hq --scope project`, or `/agent-hq:new-stack <name>` |
| A guard blocks a command you really want | The deny message names the override, e.g. `AGENT_HQ_ALLOW_FULL_SUITE=1` |
| The lead lost the thread after a long session | `/agent-hq:build-lead continue` — it restarts from `resume.md` |

## Documentation

| | |
|---|---|
| **Tutorial** | [Your first feature with agent-hq](docs/tutorial/first-feature.md) |
| **How-to** | [Add a stack](docs/how-to/add-a-stack.md) · [Add a role](docs/how-to/add-a-role.md) · [Customize for a project](docs/how-to/customize-for-a-project.md) · [Use kb-vault](docs/how-to/use-kb-vault.md) · [Update](docs/how-to/update.md) |
| **Reference** | [Profile](docs/reference/profile.md) · [hq.py](docs/reference/hq-cli.md) · [Hooks](docs/reference/hooks.md) · [Roles](docs/reference/roles.md) |
| **Explanation** | [Why agent-hq works this way](docs/explanation/why-agent-hq.md) · [Where learnings go](docs/explanation/learnings.md) |

## Status

`0.1.0` — extracted from a working setup on a production web app. The plugins
are new; expect rough edges. Changes: [CHANGELOG.md](CHANGELOG.md).

## License

[MIT](LICENSE)
