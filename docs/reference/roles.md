# Roles reference

The eleven subagent roles of the core plugin: purpose, phase, tool limits, what their brief contains, what they write
and which model they run on. Back to the [README](../../README.md).

## Common to all roles

- Spawned by a lead as `subagent_type: "agent-hq:<role>"`, with a prompt like
  `Brief: <work_root>/build/topics/<ID>-<slug>/packages/WP-NN.md. Load skill <stack skill>.` plus two or three
  sentences of context.
- Every role first reads the member contract (`process/contracts/member.md` in the plugin) and its brief. The contract
  says: work only on the brief's goal, write only owned files, report out-of-scope findings as follow-ups, never merge,
  never post, never `--no-verify`, no work IDs in product artifacts, no `git stash`, stop only your own PIDs.
- Every role ends with a handoff of at most 15 lines: `Status`, `Result`, `Evidence`, `Follow-ups`, `Question to lead`.
- Roles that touch a repo load the **stack skill named in their brief** (the lead takes it from `hq.py profile`, the
  resolved `stack_skill` of the repo the work package touches). Stack knowledge is never in the agent file.
- **Model:** the alias in the agent file. Override per role in profile `[models]`.
- **Read-only** roles have `Edit` (and some `Write`) disallowed; those that may write, write only the one result file
  their brief names. Roles in `[guardrails] read_only_roles` also get the read brake ([Hooks](hooks.md)).

## Overview

| Role | Team · phase | Tools | Model · effort | Writes |
|------|--------------|-------|----------------|--------|
| `researcher` | both · research | no Edit/NotebookEdit; Write only its note | sonnet · medium | `research.md` |
| `expert` | build · panel analysis, rebuttal, panel review | no Edit/NotebookEdit; Write only its panel file | opus · high | `panel/<role>.md` |
| `test-writer` | build · tests first | all | opus · medium | test files in the WP worktree |
| `implementer` | build · implement, fix rounds | all | opus · medium | owned source files in the WP worktree, commits |
| `reviewer` | build · review | no Edit/Write/NotebookEdit | opus · high | nothing (verdict in the handoff) |
| `ui-verifier` | build · review of visible UI | no Edit/Write/NotebookEdit | sonnet · medium | nothing (report and screenshots in the handoff) |
| `pr-shepherd` | build · handoff, CI and bot rounds | all | sonnet · medium | push, draft PR, mechanical fix commits, one timelog line |
| `archivist` | both · close | all | haiku · low | `archive/<ID>-<slug>.md`, board/timelog via `hq.py`, removes topic folder and worktrees |
| `pr-reviewer` | office · PR review | no Edit/NotebookEdit; Write only its result file | opus · high | verdict and comment drafts (the result file its brief names) |
| `issue-writer` | office · issue drafts | no Edit/NotebookEdit; Write only its draft file | sonnet · medium | issue drafts with ready-to-run `gh api` commands |
| `governance-analyst` | office · CI and repo governance | no Edit/NotebookEdit; Write only its result file | sonnet · medium | research note with a recommendation |

## researcher

- **Purpose:** collect the facts for one topic: affected files, reusable patterns, open PRs or branches, risks, open
  questions with options and a recommendation. No solution design, no judgments about people.
- **Brief:** task, result file path, which repos and docs; earlier topics only when named.
- **Sources, cheapest first:** feature cards (if feature-atlas is installed) and notes, ADRs and concepts (if kb-vault is
  installed), the repo's `rules` and `docs` from the
  profile, code via Grep/Glob, read-only `gh`, other repos only for `review.contract_pairs`, web only for library
  questions.
- **Output:** `topics/<ID>-<slug>/research.md` from the `research.md` template.

## expert

- **Purpose:** one member of the expert panel, playing exactly the role the brief names (senior UI/UX designer,
  senior developer, architect, test user or another the lead picks), arguing from its own evidence.
- **Phases:** analysis (independent, does not read other panel files) → one rebuttal round (only disagreement or
  additions) → panel review of the whole diff before the push (blocker rules; level small: one role, the one most
  relevant to the diff; level full: the same roles).
- **Brief:** role, evidence, phase, panel file path; for the test user the app's port and mode.
- **Output:** `topics/<ID>-<slug>/panel/<role>.md`; handoff with recommendation, strongest reason, biggest risk,
  expected dissent.

## test-writer

- **Purpose:** failing-first tests along the acceptance criteria, before any implementation.
- **Brief:** work-package file with goal, acceptance criteria, worktree, branch, owned test files, stack skill, repo
  rules.
- **Rules:** mock only boundaries; regression tests red with the bug and green with the fix; run only its own test
  files; commit `test(<scope>): …`. If the pre-commit hook fails because the code under test does not exist yet, it
  hands the tests over staged, not committed.
- **Output:** test files; handoff with which tests are red and why.

## implementer

- **Purpose:** make the prepared tests green in the work-package worktree, with small Conventional Commits.
- **Brief:** the work-package file; in fix rounds, the blockers to fix.
- **Rules:** touch only owned files; reuse existing code; no new flags, config keys or dependencies unless the
  decision log says so; never push, never `git stash`. Runs the stack skill's scoped per-WP gates before the handoff.
- **Output:** commits (SHA and subject), gate results, deviations from the brief.

## reviewer

- **Purpose:** independent code review of a work-package diff against `design.md`, `ledger.md`, the repo rules, the
  invariants in the brief and `review.contract_pairs`.
- **Scope:** round 1 the whole diff `<base>...HEAD`; later rounds only the fix commits.
- **Blockers (only these):** reproducible bug · behaviour without a meaningful test · violated rule, decision or
  invariant · contract drift between repos · security · needless complexity with a concrete simpler alternative.
  Everything else is a follow-up. Settled ledger entries are never reopened.
- **Output:** in the handoff (≤ 25 lines): `Verdict: approve | changes-required`, blockers with path, scenario and
  minimal fix, follow-ups. The lead records them in `ledger.md`.

## ui-verifier

- **Purpose:** check visible UI in a real browser against the design reference and `design.md`: measured geometry,
  colors, states, light and dark mode, desktop and narrow widths, keyboard focus.
- **Brief:** port, start command and the prepared UI-check worktree `<worktree.dir>/<ID>-uiv` (mocks, local flag
  patches, fixtures), and the design reference (profile `ui_check.design_source`). Without them it reports
  `blocked`; without a reference the result is "not verifiable", never PASS.
- **Output:** a table expected vs. measured and a deviation list (blocker or follow-up), screenshots as evidence.

## pr-shepherd

- **Purpose:** take a gated work package to a draft PR and keep it healthy. The only role that pushes.
- **First spawn:** verify the branch base, check commit messages for work IDs, push, open a **draft** PR with the
  repo's template in `pr_language`, add the "Review focus" section (risk card), report the link, end.
- **Later spawns:** exactly one event round (CI red, conflict, bot or human comment): classify findings, fix
  mechanical blockers in one push, draft answers for non-blockers, set `branch.<branch>.botRound`, write one
  `hq.py log … --stage bot` line. Thread replies and comments go to the lead as drafts.
- **Never:** poll or wait for CI, merge, `gh pr ready`, force-push without permission in the brief.

## archivist

- **Purpose:** close a finished topic.
- **Brief:** topic, the files to summarize, worktrees and dev-server PIDs to remove, the `resume.md` line to drop,
  and (with kb-vault) the durable knowledge to hand over. It never writes feature-atlas cards.
- **Steps:** optional knowledge handover → `archive/<ID>-<slug>.md` (≤ 40 lines: summary, final decisions, links,
  metrics, follow-ups) → `hq.py summary` and `hq.py board … Done` → delete the topic folder → remove worktrees (blocked
  if they have uncommitted changes) → drop the resume line → follow-ups for the other team into its `inbox/`.
- Never reads `board.md`, `Desk.md` or the team timelog; never commits (the lead does).

## pr-reviewer

- **Purpose:** review a colleague's PR for the owner: merge-readiness verdict, verified blockers, inline comment
  drafts in the owner's voice; re-reviews tick off earlier findings first.
- **Brief:** PR, repo, `project.context`, the repo's `rules`, the stack skill name, result file path.
- **Output:** `Verdict: merge-ready | merge-ready after nits | not merge-ready`, blockers, nits, comment drafts and a
  summary comment. Never posts; the office lead publishes after your yes.

## issue-writer

- **Purpose:** draft issues, epics and sub-issue breakdowns that follow the repo's conventions (issue templates,
  guides in `rules`/`docs`), in `pr_language`, after a duplicate search.
- **Output:** per issue title, type, labels, parent, body, and the ready-to-run command
  `gh api --method POST repos/<owner>/<repo>/issues …`. Never creates issues itself.

## governance-analyst

- **Purpose:** engineering-governance questions: CI health and failing checks, dependency-update backlog, merge queue
  and branch protection, release and deploy status, review load and PR flow.
- **Rules:** read-only `gh` only (`view`, `list`, `checks`, `run view`, GET `api`); facts about people only from
  GitHub, no judgments.
- **Output:** facts with numbers and links → options → recommendation with effort and risk.

## Your own roles

Project-specific roles live in your project's `.claude/agents/`. See [Add a role](../how-to/add-a-role.md).
