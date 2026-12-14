---
name: feature-atlas
description: Look up and keep current the project's Feature Atlas — one evidence-backed card per product feature in the knowledge base vault. Use before answering how a product feature works or what a change affects, when briefing agents at intake (affected cards, dependencies, invariants), when reviewing a pull request (which features own the changed files), after a product pull request was merged (mark cards stale), and when stale cards should be refreshed. To build cards for the first time use the atlas-build skill.
---

# Feature Atlas

One card per product feature, inside the kb-vault knowledge base at `[kb].atlas_dir` (default
`Product/Feature Atlas`): what the feature does, how it works, what it depends on, its invariants, and where it lives
in the code, every statement with evidence `repo:path:line` and the commit per repository it was checked at. Set it up
with `feature-atlas:feature-atlas-init`; generate cards with `feature-atlas:atlas-build`. Other vault notes (ADRs,
concepts, implementation notes) are the `kb-vault:kb-vault` skill's.

All commands: `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/atlas.py <command>` from the project folder (it finds the
profile by walking up; `--profile PATH` overrides). Below, `atlas.py` stands for that call.

## Look something up

| Question | Command |
|---|---|
| Which cards are about X? | `atlas.py find <terms>` — cards only, best first, with their stale state (`--area A`, `--limit N`, `--no-stale`) |
| Which feature does this file or folder belong to? | `atlas.py owner <path>...` — accepts `key:path`, `<repo folder>/path`, absolute paths; follows moved files |
| What does a feature depend on, what depends on it? | `atlas.py deps "<card title>"` |
| Which cards are out of date? | `atlas.py stale [titles] [--area A] [--fetch]` (code compared), `atlas.py marked` (status not verified) |

Then read only the two or three cards that fit. Do not load `Feature Atlas - All Features.md` or `.index/atlas.json`
into context.

## How far to trust a card

- `status: verified` and "code unchanged": use it and cite the card.
- "CODE CHANGED since card" or `status: stale`: it describes an older state. Read it for orientation, check the
  statements you rely on in the current code, and say that you did.
- `status: draft`: a starting point, not an agreed fact.
- "(inferred)" or "(unverified)" next to a statement: not backed by code evidence.
- Flag values in production, runtime behaviour and usage numbers are never in the atlas.

## Where it plugs into the agent-hq loop

| Phase | Who | What |
|---|---|---|
| Intake | lead | `find` / `owner` / `deps` -> affected cards with their stale state **and their `## Invariants`** go into the brief as "Known from the atlas" |
| Research | researcher | Starts at the cards; names the cards it used and their stale state |
| Review | reviewer, expert panel | A violated invariant from the brief is a blocker |
| PR review | pr-reviewer | `owner <changed files>` -> affected features, dependencies, known findings |
| Issue writing | issue-writer | Terms, routes and paths from the cards |
| Merge detected | lead | `atlas.py mark-stale --repo <key> --pr <n>` -> cards set to `status: stale`, index rebuilt. No agent |

## Invariants

A card's `## Invariants` lists rules a change must never break (for example "the client and server checksum
functions must produce identical keys"). The lead quotes them in briefs; reviewer and panel treat a violation as a
blocker. Only the lead adds or changes one, only after the owner confirmed it, with the source. Readers and authors
may propose candidates (shared vocabularies, contracts across repositories); they stay proposals until confirmed.

## Keep it current

- Product PR merged: `atlas.py mark-stale --repo <key> --pr <number>` (needs `gh` and `github` on the repo in the
  profile). Without GitHub: `--range A..B` or `--files <paths>`. `--dry-run` shows what would happen.
- After any manual card change: `atlas.py index` (rewrites `.index/atlas.json`, `Feature Atlas - All Features.md`
  and the area table in `Feature Atlas.md`, and reports broken `depends_on`, duplicate titles, low evidence).
- A new feature has no card: `atlas.py owner <new folder>` says "no card lists this path". Rerun
  `feature-atlas:atlas-build <area>` for that area (the areas file decides where the folder belongs), or write one
  card to `${CLAUDE_PLUGIN_ROOT}/CARD_SPEC.md` and have a verifier check it.
- **Stale cards are refreshed in batches**, not per merge: on the owner's request or in a retro round, one verifier
  agent per card or small group. Procedure: `references/atlas.md`.
- A finding from `Feature Atlas - Findings.md` that became an issue gets the issue link in that note.

## Rules

- Cards are written and refreshed by agents to the card spec, not freehand: `${CLAUDE_PLUGIN_ROOT}/CARD_SPEC.md`.
  The archivist never writes cards.
- No internal topic or review ids, secrets, personal data or real user content in cards.
- If the vault is a git repository, the lead commits only the card paths it touched (kb-vault rules).

Card format, evidence rules and status lifecycle: `${CLAUDE_PLUGIN_ROOT}/CARD_SPEC.md`. Script details and the batch
refresh: `references/atlas.md`.
