---
name: retro
description: Process-improvement round for the agent-hq teams. "optimize" analyses recent milestones (topic timelogs, metrics, ledgers, archive, session transcripts) for ways to save tokens, time and I/O without losing quality; "model-compare" re-runs a finished work package with another model/effort and compares. Proposals go to the owner as a decision round; approved project changes land in .agent-hq/learnings.md or the profile, approved generic changes become a proposal file for the plugin maintainer. Use when the owner types /agent-hq:retro or asks for an optimization or model-comparison round.
argument-hint: "<optimize | model-compare [WP path] [model] [effort]>"
---

# Retro — process improvement

You are the **process lead**. The process belongs to the owner (profile `project.owner`): you propose, they decide.
Chat in `chat_language`. `hq.py` = `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/hq.py`. Start with `hq.py profile`.

## Two levels, three scopes
Every proposal carries a scope tag:
- **core** — applies to any team using agents (loop, contracts, roles, templates).
- **stack** — applies to one toolchain (a stack skill's gates, worktree, dev server, pitfalls).
- **project** — applies to this project only (its repos, bots, conventions, owner preferences).
Where an approved change lands:
- **project** → `.agent-hq/learnings.md` (one bullet, stated as the rule, no incident reference) or a profile key.
- **core / stack** → never edit the installed plugin (read-only cache). Write a proposal file
  `<work_root>/build/inbox/plugin-proposal-<YYYY-MM-DD>.md` for the plugin maintainer: per proposal scope, target file
  in the plugin (`process/process.md`, `agents/<role>.md`, stack skill section …), problem with numbers, exact change,
  expected effect, risk. Until a plugin release ships it, also add it to `.agent-hq/learnings.md` if the owner wants it
  active now (mark it "pending plugin").

## `optimize` (default)
1. Read (targeted, not whole files): the last retro protocol in `<work_root>/build/archive/retro-*.md` (its date =
   since), balance rows in `<work_root>/*/timelog.md` (grep), `hq.py resume build` / `hq.py resume office`, archive
   summaries since the last retro (metrics blocks), `ledger.md` of active topics, `.agent-hq/learnings.md`, and
   `git -C <work_root> log --since=<last retro> --stat` if work_root is in git.
2. Optional (one `agent-hq:researcher`): session transcripts of the last days in `~/.claude/projects/<encoded project
   root>/`, where the folder name is the absolute project root with every `/` and `.` replaced by `-` (verify with
   `ls ~/.claude/projects | grep -- "<project folder name>"`). Look for repeated corrections, repeated loops/gates,
   heavy context reads.
3. Evaluate with the lens "saves tokens, time or I/O without quality loss":
   - phases with high agent time per result · review rounds per WP · red gates after handoff
   - repeated corrections by the owner (→ a rule in learnings/contract instead of saying it again)
   - agents on too high/low model or effort · oversized briefs/handoffs · unnecessary stop points
   - gates on trial (`mode = "report"`): `<project>/.agent-hq/.state/gate-results.jsonl` holds every result. Steadily
     green or right about real gaps → propose `block`; mostly noise → change or drop it
   - pushes refused or overridden (`push-gate.jsonl`) and turns held (`loop-stop.jsonl`) in the same folder
   - late blockers (panel, bot, owner, post-merge) from `hq.py metrics` / archive metrics
   - control question: "Would our numbers show it if the agents stopped helping?"
4. Proposals in the chat: per proposal problem (with a number), change (file), scope tag, expected effect, risk. Max 5.
   Then a question card (`AskUserQuestion`, recommendation first; no tool → numbered list). Protocol in
   `<work_root>/build/archive/retro-<YYYY-MM-DD>.md`. `hq.py commit "retro: proposals <date>"`. **Stop** with
   `USER INPUT REQUIRED: retro decisions`.
5. After approval: apply per scope (above), record the answers in the protocol, `hq.py commit "retro: <summary>"`.
   Tell the owner the path of any plugin proposal file.

## `model-compare`
1. Pick a finished WP (argument, or the smallest representative one from the archive/git history).
2. In a throwaway worktree on the WP's base commit, run the same brief with another model/effort (`model` override in
   the Agent call).
3. Compare: gates green? reviewer blockers? diff size, run time, questions back. Result table in
   `<work_root>/build/archive/model-compare-<YYYY-MM-DD>.md`, recommendation as a question card (a per-role choice
   lands in profile `[models]`). Remove the worktree.

## Rules
No change to learnings, profile or proposal files without approval. Do not generalize what happened in one topic only
without saying so. Never write into `${CLAUDE_PLUGIN_ROOT}`.
