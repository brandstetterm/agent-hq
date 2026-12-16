# agent-hq

**Stop babysitting Claude Code. You make the calls — a team of agents delivers a tested draft PR, checked by an independent reviewer agent.**

agent-hq turns your Claude Code session into a team lead. It runs each task through research, your decisions,
tests-first code, gates and an independent review, using eleven specialist subagents, and keeps the whole trail as
Markdown in your repo. Extracted from a process that was sharpened on a production web app.

[![MIT license](https://img.shields.io/badge/license-MIT-blue)](LICENSE)
[![Release](https://img.shields.io/github/v/release/brandstetterm/agent-hq)](https://github.com/brandstetterm/agent-hq/releases)
[![CI](https://github.com/brandstetterm/agent-hq/actions/workflows/ci.yml/badge.svg)](https://github.com/brandstetterm/agent-hq/actions/workflows/ci.yml)
![Claude Code plugin](https://img.shields.io/badge/Claude%20Code-plugin-ff5a36)

![agent-hq: 1 the core plugin with the workflow, 2 a stack skill for your tech stack (install a pack or create your own), 3 your project's memory: decisions, research, review ledger, archive and learnings as Markdown in your repo, plus an optional knowledge base and feature atlas](docs/img/overview.png)

## Why agent-hq

A single Claude Code session plans, codes, tests and grades its own work. That is fast for small things. On real
features it is where things go wrong:

| | One Claude Code session | agent-hq |
|---|---|---|
| **Who checks the code** | The agent that wrote it | An independent, read-only reviewer with a fixed definition of a blocker |
| **"Tests pass"** | The agent says so | A script runs your gates and a hook refuses the push while they are not green; the full suite runs in CI on the draft PR |
| **Tests** | Written after the code, if at all | Written first, by a different agent, from the acceptance criteria |
| **Decisions** | Made on the fly, buried in the chat | Asked as question cards with a recommendation, logged, never silently reverted |
| **Your job** | Steer every step, correct the same mistakes again | Answer decisions and review a draft PR — two planned stops per task |
| **After a context reset** | A compacted summary of the chat | Every decision and finding is a committed file; a fresh session continues from the topic's `status.md` |
| **Guardrails** | The permission rules you set up yourself | Prebuilt hooks block `--no-verify`, merges, killing your dev server, unlimited review-bot fix rounds |
| **Learning** | A `CLAUDE.md` you maintain by hand | Metrics per task; `/agent-hq:retro` proposes rules from the corrections you had to repeat |

**From production use:** over ten weeks on a production web app, the process finished 99 build topics and 14
office items (PR reviews, issue writing, governance). 80 of the 99 topics ended in a merged pull request; the rest
were research, triage or deliberately handed elsewhere. The process itself went through 11 versions in that time,
5 of them from retrospective rounds.

### Is it for you?

**A good fit** if you build features and fix bugs in a codebase where quality matters, and you would rather review
a draft PR than watch a terminal.

**Not the right tool** for one-line fixes (just ask Claude, or use `fast:`), throwaway prototypes, or a tight token
budget: a full task runs several subagents and costs more than one session. It needs Claude Code, OpenCode or Codex.

## In 60 seconds

| You type | The team does | You get |
|----------|---------------|---------|
| `/agent-hq:build-lead Add CSV export to the reports page` | Researches the code, asks you 1–4 decisions as question cards, writes failing tests, implements, runs lint/types/tests itself, has an independent reviewer check the diff | A **draft PR** with a "Review focus" card, and the whole trail as Markdown notes in your repo |
| `/agent-hq:office-lead review PR #482` | The back office (colleagues' PRs, issue drafts, CI triage): reads the PR against your rules and known invariants | A verdict and inline comment drafts — posted only after your "yes" |
| `/agent-hq:retro` | Reads metrics and the corrections you had to repeat | Up to five process changes for you to approve |

Nothing is published in your name without your yes: no comments, reviews, issues or merges. The team may push its
own draft-PR branch and re-run CI.

## Quickstart

Requirements: Claude Code ([OpenCode and Codex](docs/how-to/use-another-harness.md) work too), `git`, `gh` (logged in), Python ≥ 3.9 for the bundled `hq.py` helper.

```bash
# 1 · once per machine
claude plugin marketplace add brandstetterm/agent-hq

# 2 · in your project root: core + the packs your repos need
claude plugin install agent-hq@agent-hq --scope project
claude plugin install stack-typescript@agent-hq --scope project     # any TypeScript repo
claude plugin install stack-react@agent-hq --scope project          # + React UI (Vite or any bundler)
claude plugin install stack-nextjs@agent-hq --scope project         # + Next.js
claude plugin install stack-python@agent-hq --scope project         # Python (pip, Poetry or uv)

# optional: a live view of the loop beside the chat
claude plugin install loop-panel@agent-hq --scope project

# optional, later: the knowledge base and the feature atlas (see "Your project's memory")
claude plugin install kb-vault@agent-hq --scope project
claude plugin install feature-atlas@agent-hq --scope project
```

Stack packs are layers and install together: `stack-nextjs` needs `stack-react` and `stack-typescript`,
`stack-react` needs `stack-typescript`. A Next.js repo sets `stack = "nextjs"` and loads all three, base first.

```text
# 3 · inside Claude Code, in the project
/agent-hq:init
```

`init` detects your repos (or the subprojects of a monorepo) and their stacks, asks a few questions (your name, chat language, where notes live) and writes
the files below, including gates for the tools it finds. It never overwrites anything and is safe to re-run.

```text
# 4 · check
/agent-hq:init --check        ✓ profile valid · ✓ work root writable · ✓ stack skills installed for web, api
```

Smoke-test the setup with a small job (`/agent-hq:build-lead fast: <small fix>`), then give the team a real feature:
`/agent-hq:build-lead <feature or issue URL>`.

## How it works

![You chat with the lead; the lead delegates one work package at a time to the build or office team](docs/img/team.png)

The **lead** is your Claude session after `/agent-hq:build-lead`. It never writes product code. It cuts the work into
work packages (one subagent, one job, its own files), runs the deterministic gates itself and keeps the notes. It
stops at exactly two places: when it needs a **decision** from you and when a **draft PR is ready**. `fast:` skips
research and decisions for small, clear jobs; gates and review always run. Every part and role:
[Building blocks](docs/reference/building-blocks.md).

![The build loop: twelve steps by lead, subagents and you](docs/img/build-loop.png)

### Gates that hold

The order of steps and the checks are code, not just instructions ([How the loop works](docs/explanation/the-loop.md)):

- **Your own gates.** Types, lint, tests or a threshold of your own, e.g. `/agent-hq:add-gate mutation score of changed
  code at least 90 %`. They run on every change; a branch is pushed only when they are green for its last commit. New
  thresholds start in report mode, until you trust them ([Add your own gate](docs/how-to/add-a-gate.md)).
- **Every fix goes the same way.** Red gate, reviewer, CI, bot or you: back to Implement, then gates and review again.
- **The PR is watched** in the background without using tokens; red CI, conflicts and comments wake the lead
  ([Watch pull requests](docs/how-to/watch-pull-requests.md)).
- **You can look in.** `/loop-panel` (optional plugin) shows where a topic stands
  ([Use the loop panel](docs/how-to/use-the-loop-panel.md)):

![The loop panel: current step highlighted, gate results and PR state on their steps](docs/img/loop-panel.png)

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

## Your project's memory

The pull request is half of what you get. The other half is a written record of **why** the code looks the way it
does. It is committed next to the code, so it is still there in six months — for you, for a new teammate and for the
next session. It comes in three tiers; each one costs more and knows more than the one before:

| | **Logbook** — always | **Knowledge base** — optional | **Feature atlas** — optional |
|---|---|---|---|
| Plugin · folder | core · `notes/work/` | [`kb-vault`](docs/how-to/use-kb-vault.md) · `notes/` | [`feature-atlas`](docs/how-to/build-a-feature-atlas.md) · `notes/Product/Feature Atlas/` |
| Answers | What happened in B-014, and why? | How is the system built, and what did we decide? | What does feature X do, which files belong to it, what depends on it, what must never break? |
| Holds | one folder per task, archive note per PR | architecture, architecture decision records (ADRs), implementation notes, concepts, meetings | one card per feature with code evidence, dependencies and invariants |
| Grows by | every step of the loop (see below) | itself: when a topic closes, the archivist files what lasts — a real decision becomes an ADR, a pitfall an implementation note | a separate generation run (`/feature-atlas:atlas-build`), then upkeep: a merge marks affected cards stale |
| Cost | nothing extra | nothing extra | one large run with many agents; start with one area |

Nothing moves between tiers: the logbook keeps its archive note, the knowledge base gets the lasting part in its own
form. All three open as one vault. In the loop:

- **Decisions with their reasons**, not only the result: every question card, its options and your answer.
- **Nothing lives only in a chat.** Subagents write their result to a file and hand the lead a short summary
  (≤ 15 lines). A fresh session continues from the topic's `status.md`; you see what waits on you in `Desk.md`.
- **One archive note per topic**, linked to its PR: decisions, metrics, follow-ups.
- **The team learns.** `/agent-hq:retro` reads the archive and turns repeated corrections into rules you approve
  (`learnings.md`), so the same mistake is not made twice.
- **With the knowledge base**, research starts from what the team already wrote down instead of from zero.

**Why a feature atlas, if it costs more?** Without it, every agent re-learns your product from the code on every task.
With it, the lead puts the affected features, their dependencies and their invariants into the brief before work
starts, and the reviewer treats a broken invariant as a blocker — the knowledge that otherwise lives only in people's
heads and that agents break most often. Every claim carries `repo:path:line` evidence and is checked by a verifier
during the build. Worth it for large or long-lived products, several repos with contracts between them, or several
people on one codebase; skip it for small projects and prototypes. Details:
[Build a feature atlas](docs/how-to/build-a-feature-atlas.md).

It is plain Markdown in your repo — no database, no service. Search it with `grep`, open it as an
[Obsidian](https://obsidian.md) vault, review it in a pull request. Which step writes what in the logbook:

| Moment | File | Written by |
|--------|------|------------|
| A task arrives | new folder `topics/B-014-…/` with its `status.md` | lead via `hq.py` |
| Research | `research.md`: facts, affected files, risks, open questions | researcher |
| Expert panel | `expert-panel.md`: one perspective per role, with evidence | lead (roles), experts |
| Decision round | decision log in `design.md`: question, options, your answer | lead |
| Design | `design.md` revision, one brief per work package in `packages/WP-01.md` | lead |
| Review | `ledger.md`: every finding with its decision; later rounds never reverse it | lead, from reviewer findings |
| Every step and stop | `status.md`, `timelog.md`; from them `board.md`, `resume.md`, `Desk.md` | lead via `hq.py` |
| Done | `archive/B-014-….md`: decisions, PR links, metrics, follow-ups | archivist |

## What gets created in your project

![Every folder and Markdown file init creates; the work folder opens as an Obsidian vault](docs/img/init-files.png)

```text
my-project/
├── .agent-hq/
│   ├── profile.toml        ✎ you   repos, base branches, stacks, gates, ID prefixes, what counts as "external"
│   ├── learnings.md        ✎ retro project-only rules, added when you approve them
│   ├── loop.toml           ✎ you   optional: your changes to the loop
│   └── .state/             ⚙       where topics stand, gate results; local, ignored by git
├── .claude/settings.json   ⚙ init  "ask first" prompts for comments, issues, reviews (merged, never replaced)
├── CLAUDE.md               ⚙ init  a short agent-hq block for every session
└── notes/work/             ⚑ team  the team's working state — plain Markdown, commit it
    ├── README.md                   rules of this folder
    ├── Desk.md             ⚙ hq.py what waits on you right now
    ├── me/tasks.md         ✎ you   drop new tasks here
    ├── build/  office/             one area per team
    │   ├── board.md        ⚙ hq.py Backlog → Research → Decision → Design → Ready → In Progress → Review → Done
    │   ├── resume.md       ⚙ hq.py open topics with next step, open follow-ups
    │   ├── inbox/                  incoming work, one file each
    │   ├── topics/B-014-csv-export/
    │   │   ├── status.md           column, open question, next step, PRs
    │   │   ├── research.md  design.md  ledger.md  expert-panel.md  timelog.md
    │   │   └── packages/WP-01.md   the brief one subagent works from
    │   └── archive/                finished topics with metrics
    └── .gitignore                  screenshots, logs and exports stay local
```

✎ you edit · ⚑ the team writes · ⚙ generated — don't edit by hand. The work folder is a valid
[Obsidian](https://obsidian.md) vault (plain links, no plugins); any editor works.

## How it compares

agent-hq works next to these tools rather than replacing them.

| | Focus | Where it stops |
|---|---|---|
| **One Claude Code session** | Fast, flexible, one context for everything | Wherever you stop it |
| **[superpowers](https://github.com/obra/superpowers)** | Skills that make one session disciplined: TDD, debugging, planning | Inside your session — install it alongside agent-hq |
| **[spec-kit](https://github.com/github/spec-kit)** | Spec → plan → tasks as documents | Hands tasks to an agent; agent-hq can start from such a spec |
| **[BMAD Method](https://github.com/bmad-code-org/BMAD-METHOD)** | Agile personas for planning and story documents | Broad method; heavier setup |
| **agent-hq** | The delivery loop: decisions, tests first, gates, independent review | A reviewed draft PR; merging stays yours |

## FAQ

<details><summary><b>What does it cost?</b></summary>

A full task runs several subagents (research, tests, implementation, review), so it uses more tokens than one session
doing everything. We have no reliable token multiple yet; measure it on your own tasks. Levers: `fast:` skips research
and decisions for small jobs, review rounds are capped, and `[models]` puts cheaper models on roles like the archivist
or researcher.
</details>

<details><summary><b>Which models does it use?</b></summary>

Each role has a model alias in its agent file; override any role in `[models]` of `.agent-hq/profile.toml`
([Profile](docs/reference/profile.md#models)).
</details>

<details><summary><b>What leaves my machine?</b></summary>

Your code goes to GitHub the usual way: the team pushes its own draft-PR branch. Anything published in your name —
comments, reviews, issues, API writes — asks first; merging and marking a PR ready are blocked. The PR watcher only reads, through your `gh` login. Notes stay in your
repo. The models see what your harness sees.
</details>

<details><summary><b>Can I use it with superpowers or my own skills and agents?</b></summary>

Yes. agent-hq's skills and agents are namespaced (`agent-hq:…`), and your own agents can join the team
([Add a role](docs/how-to/add-a-role.md)).
</details>

<details><summary><b>Does it work for a team?</b></summary>

agent-hq is built for one owner per lead session. In a team, share the rules — commit `profile.toml` and
`learnings.md` — and give each person their own notes folder (or keep notes in a separate git repo with
`work.git = true`), so topics never conflict. `office-lead` is the team-facing part: it drafts
reviews of colleagues' PRs in your voice.
</details>

<details><summary><b>Does it work in a monorepo?</b></summary>

Yes. Each subproject gets its own entry with its own stack, e.g. `apps/web` and `services/worker`
([Monorepos](docs/how-to/customize-for-a-project.md#monorepos)).
</details>

<details><summary><b>My repo uses several stacks, or a framework without a pack.</b></summary>

`stack` takes a list, loaded base first: `stack = ["typescript", "my-layer"]` loads the built-in TypeScript pack and
your project skill `stack-my-layer` on top ([Add a stack](docs/how-to/add-a-stack.md#build-on-a-built-in-base)).
</details>

<details><summary><b>How do I remove it?</b></summary>

`claude plugin uninstall agent-hq@agent-hq` (and the stack packs), then delete `.agent-hq/`, the notes folder, the
agent-hq block in `CLAUDE.md` and the ask-first rules `init` added to `.claude/settings.json`.
</details>

## Extend it

| You want to … | Extension point | Guide |
|---------------|-----------------|-------|
| Use another tech stack (Go, Java, Flutter …) or a framework layer on TypeScript | A **stack skill** — project-local or as a pack, alone or on a built-in base | [Add a stack](docs/how-to/add-a-stack.md) |
| Add a check every change must pass | A `[[gates]]` entry, `/agent-hq:add-gate` | [Add your own gate](docs/how-to/add-a-gate.md) |
| Change the steps of the loop | `.agent-hq/loop.toml` | [Customize the loop](docs/how-to/customize-the-loop.md) |
| Add rules only this project needs | `.agent-hq/learnings.md` or the profile | [Customize for a project](docs/how-to/customize-for-a-project.md) |
| Add a specialist role | An agent file in your project's `.claude/agents/` | [Add a role](docs/how-to/add-a-role.md) |
| Change the process for everyone | A proposal from `/agent-hq:retro`, then a PR here | [Contributing](CONTRIBUTING.md) |

**A new stack in two minutes:** run `/agent-hq:new-stack go` in the project. It reads your lockfiles, test runner
and CI, drafts `.claude/skills/stack-go/SKILL.md` with the seven required sections (Coding conventions, Testing,
Gates, Worktree, Dev server, Pre-PR review round, Known pitfalls) and sets `stack = "go"` for that repo in the
profile. A framework on TypeScript or Python? Draft only the layer and keep the base:
`stack = ["typescript", "my-layer"]`. When a second project needs it, move it into this repo as `plugins/stack-go`.

## When something goes wrong

| Symptom | Fix |
|---------|-----|
| "No profile found" | Run `/agent-hq:init` in the project root (the folder you start Claude in) |
| A brief names a stack skill that isn't installed | `claude plugin install stack-<name>@agent-hq --scope project`, or `/agent-hq:new-stack <name>` |
| A guard blocks a command you really want | The deny message names the override, e.g. `AGENT_HQ_ALLOW_FULL_SUITE=1` |
| A push is refused: "push gate" | The gates are not green for the last commit; the message names the command. Softer: `[loop] enforce = "warn"` |
| The lead lost the thread after a long session | `/agent-hq:build-lead continue` — it restarts from the topics' `status.md` |

## Documentation

| | |
|---|---|
| **Tutorial** | [Your first feature with agent-hq](docs/tutorial/first-feature.md) |
| **How-to** | [Add your own gate](docs/how-to/add-a-gate.md) · [Watch pull requests](docs/how-to/watch-pull-requests.md) · [Customize the loop](docs/how-to/customize-the-loop.md) · [Use the loop panel](docs/how-to/use-the-loop-panel.md) · [Add a stack](docs/how-to/add-a-stack.md) · [Add a role](docs/how-to/add-a-role.md) · [Customize for a project](docs/how-to/customize-for-a-project.md) · [Use kb-vault](docs/how-to/use-kb-vault.md) · [Build a feature atlas](docs/how-to/build-a-feature-atlas.md) · [Use OpenCode or Codex](docs/how-to/use-another-harness.md) · [Update](docs/how-to/update.md) |
| **Reference** | [Building blocks](docs/reference/building-blocks.md) · [Profile](docs/reference/profile.md) · [hq.py](docs/reference/hq-cli.md) · [gates.py, loop.py, pr_watch.py](docs/reference/loop-cli.md) · [Hooks](docs/reference/hooks.md) · [Roles](docs/reference/roles.md) |
| **Explanation** | [Why agent-hq works this way](docs/explanation/why-agent-hq.md) · [How the loop works](docs/explanation/the-loop.md) · [Where learnings go](docs/explanation/learnings.md) |

## Status

`0.6.0` — young, but extracted from a process in daily production use. Expect rough edges and tell us about them in
[issues](https://github.com/brandstetterm/agent-hq/issues). Changes: [CHANGELOG.md](CHANGELOG.md).

## License

[MIT](LICENSE)
