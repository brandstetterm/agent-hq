# Why agent-hq works this way

The reasoning behind the design: why a lead with subagents, why you answer only in chat, why tests come first and the
lead runs the gates, why review is independent, why the notes live in your project, why guardrails are hooks, and what
the metrics are for. Back to the [README](../../README.md).

## A lead that does not write code

One long Claude session that researches, decides, codes, tests and reviews its own work runs into three problems.
Its context fills with file dumps and old attempts, so it gets slower and forgets earlier decisions. It judges its own
work, so it tends to call it done. And when something goes wrong you cannot tell which step caused it.

agent-hq splits the work. Your session becomes the **lead**: it plans, asks, briefs, runs the gates and keeps the
notes, but it never writes product code or tests. Each piece of work goes to a **subagent** with one job and one brief:
a researcher, a test-writer, an implementer, a reviewer. A subagent starts with a fresh context that holds only its
brief, the member contract and the stack skill. It writes its result into a file and returns at most 15 lines. The
lead keeps a small context and can run for a whole feature. When it gets close to `limits.context_restart_pct`, it
notes the next step in the topic's `status.md` and you continue in a fresh session.

A **work package** is the unit of delegation: one agent, one goal, its own files, its own worktree. Packages with
disjoint files run in parallel. One issue still becomes one PR; packages are internal.

## You stay the product owner, in the chat

The process has exactly two kinds of stops that need you: a **decision** and a **draft PR ready for review**. Everything
else, including fixing CI and bot findings on the team's own draft PR, runs without you.

Decisions come as question cards: at most four questions, each with two to four options and the lead's
recommendation first. The lead only asks what your answer really changes. Conventions and defaults it decides itself
and writes into the design, where you can see and correct them. With an expert panel, only the points where the
experts disagree reach you. Your answer goes verbatim into the decision log, and later rounds never reverse it
silently: a reviewer that disagrees has to ask.

The chat is your only interface on purpose. You do not have to watch a dashboard or read boards. `Desk.md` lists what
waits on you, generated from the status of the topics. Every lead turn ends with one line: `USER INPUT REQUIRED`, `REVIEW READY` or
`WORKING`.

## Nothing leaves your machine without your yes

PR comments, review submissions, issues, thread replies and anything on someone else's branch are **external effects**.
The lead drafts them, shows you the exact text and runs exactly that text after your yes. The list is in the profile
(`[external_effects] ask`), and `init` also turns it into Claude Code permission prompts. Only a few things are
**standing approvals**: pushing the team's own draft-PR branch, fix pushes to it, CI re-runs, archiving after merge.
Merging and marking a PR ready are always yours.

## Tests first, gates run by the lead

The test-writer writes failing tests along the acceptance criteria **before** the implementer starts. The tests then
describe the agreed behaviour rather than whatever the code happens to do, and a regression test proves itself by
being red first.

Quality is never judged by eye. After the implementer, the **lead runs the gates itself**: lint, format check, type
check and the scoped tests, as listed in the profile's `[[gates]]` (or the stack skill's section Gates). A script runs
them and a hook refuses the push without its record, so it does not depend on the lead remembering
([How the loop works](the-loop.md)). A green gate is a fact; "looks good" from the agent
that wrote the code is not. Gates are scoped to the changed files and their tests, because full suites are slow, flaky
for reasons unrelated to the change, and burn context. Before the first push come the wider handoff gates, so CI is not
the first place a failure shows up.

## Independent review with a fixed blocker list

The reviewer never wrote the code it reviews, and it is read-only. It checks the diff against the design, the ledger,
the repo rules and the cross-repo contracts, and it may block for only six reasons: a reproducible bug, behaviour
without a meaningful test, a broken rule or decision, contract drift, security, or needless complexity with a concrete
simpler alternative. Everything else is a follow-up.

The fixed list is what makes review converge. Taste-based findings would produce a new round every time. Round two
looks only at the fix diff, every finding and its decision stays in `ledger.md`, and after `review.max_rounds` the rest
goes to you instead of looping. When a panel ran (only for real design decisions; its level follows the risk), it
reviews the whole diff once more before the push: one role at level small, the same roles at level full.

## Notes in your project, in plain Markdown

Status, research, designs with decision logs, ledgers, timelogs and the archive live in the **work root** inside your
project, as plain Markdown. That has several effects:

- A fresh session, another machine or a teammate can continue from the topic files.
- The trail of why something was built a certain way is reviewable and versioned with git.
- Any editor works; the folder is also a valid Obsidian vault.
- You own the data. Nothing is in a service or in the plugin.

Where a topic stands is in exactly one small file, its `status.md`. Board, resume and Desk are generated from these files:
parallel sessions write different files and cannot overwrite each other, and an overview never says something else than
the topic. A database would do this too, but it cannot be read in an editor, merged by git or corrected by hand. Work IDs stay in the notes: `hq.py idcheck` stops them
before they reach product code, commits or PR text.

## Guardrails as hooks, not as instructions

Prompts say "never use `--no-verify`", "never merge", "stop only your own process". Under pressure, after a long
session or in a subagent that skimmed its contract, an instruction can be ignored. A hook cannot. The core guard blocks
hook bypasses, merge and ready, broad process kills, pushes past the bot-round cap, and whole-file reads of large files
by read-only roles. Stack packs add their own, such as the scoped-test guard for pnpm repos. Each deny message says what
to do instead. Overrides exist, but only as an env variable the owner sets on purpose.

Rules that need judgement stay in the contracts. Rules that can be checked mechanically become hooks.

## The plugin has no project facts

The process, roles and templates are the same in every project; the profile and `learnings.md` hold everything
specific. Stack knowledge lives in stack skills that the brief names, not in the agent files. The same eleven roles
therefore work in a Next.js repo, a Python service or any stack you add, and an update to the plugin never overwrites
your rules.

## Metrics that would show if it stopped helping

Activity numbers (tokens, agent minutes) say little alone. `hq.py metrics` therefore counts results per topic:
blockers per stage, review rounds, agent time, time from PR to merge, prod versus test lines, and fix or revert PRs on
the same files within 14 days of the merge, a signal that something slipped through.

The most important signal is **where** blockers are found. A blocker caught by the gates is cheap. One found by the
panel, a review bot, you, or after the merge means an earlier stage missed it. `/agent-hq:retro` looks at exactly that,
plus the corrections you had to repeat, and proposes changes. Its control question: would our numbers show it if the
agents stopped helping?

## Related

- [Where learnings go](learnings.md)
- [Roles reference](../reference/roles.md) · [Hooks reference](../reference/hooks.md)
- [Your first feature](../tutorial/first-feature.md)
