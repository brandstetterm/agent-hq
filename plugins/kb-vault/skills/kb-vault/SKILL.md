---
name: kb-vault
description: Look up and maintain the project's long-term knowledge base vault — the Feature Atlas (how a feature works, which feature a file belongs to, what depends on it), concepts, ADRs, implementation notes and meeting results. Use before answering how a product feature works or what a change affects, when briefing agents at intake, when a product pull request was merged (mark Feature Atlas cards stale), when stale cards should be refreshed, and when durable results of a topic should be stored in the vault.
---

# Knowledge base vault

The vault (`[kb].root` in `.agent-hq/profile.toml`) holds **long-term knowledge**: what stays true after a piece of
work is closed. The agent teams' **working state** (`[work].root`: boards, topics, verdicts, timelogs) usually sits
inside the vault but is a different zone with different rules. When sources disagree: code wins over the vault, the
vault wins over the working state. Zone layout and routing: `references/zones.md`.
Set it up with the `kb-vault:kb-vault-init` skill.

All commands: `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/atlas.py <command>` from the project folder (it finds the
profile by walking up; `--profile PATH` overrides). Below, `atlas.py` stands for that call.

## Look something up

| Question | Command |
|---|---|
| What do we know about X? | `atlas.py find <terms>` — cards plus all other vault notes, skipping the working state (`--work` includes it; `--cards-only`, `--notes-only`, `--area A`) |
| Which feature does this file or folder belong to? | `atlas.py owner <path>...` — accepts `key:path`, `<repo folder>/path`, absolute paths; follows moved files |
| What does a feature depend on, what depends on it? | `atlas.py deps "<card title>"` |
| Which cards are out of date? | `atlas.py stale [titles] [--area A] [--fetch]` (code compared), `atlas.py marked` (status not verified) |

Then read only the two or three notes that fit. Do not load `Feature Atlas - All Features.md` or `.index/atlas.json`
into context.

How far to trust a card:
- `status: verified` and "code unchanged": use it and cite the card.
- "CODE CHANGED since card" or `status: stale`: it describes an older state. Read it for orientation, check the
  statements you rely on in the current code, and say that you did.
- `status: draft` (or a note with `seed`): a starting point, not an agreed fact.
- Flag values in production, runtime behaviour and usage numbers are never in the atlas.

## Where it plugs into the agent-hq loop

| Phase | Who | What |
|---|---|---|
| Intake | lead | `find` / `owner` / `deps` -> affected cards (with stale state), concepts, ADRs **and their `## Invariants`** go into the brief as "Known from the vault" |
| Research | researcher | Vault is source one (`find` without `--work`; earlier topics only via `--work` when the brief says so); names the cards it used and their stale state |
| Review | reviewer, expert panel | Treat a violated invariant from the brief as a blocker |
| PR review | pr-reviewer | `owner <changed files>` -> affected features, dependencies, known findings |
| Issue writing | issue-writer | Terms, routes and paths from the cards |
| Merge detected | lead | `atlas.py mark-stale --repo <key> --pr <n>` -> cards set to `status: stale`, index rebuilt. No agent |
| Close | archivist | Durable results go into the long-term zones as the brief says, before the topic folder is removed |

## Store something

1. Search first (`find`). Update the existing note when one covers the subject; never write a second copy.
2. File it by `references/zones.md` (inbox if unclear). Start from the vault's `Meta/Templates/`.
3. Frontmatter `type`, `status`, `updated`, and `verified` for technical statements. Name the source
   (`repo:path:line`, PR, issue, document). Separate fact, decision, assumption and open question.
4. Link related notes with plain Markdown links (`[Title](<../Zone/Title.md>)`, no wiki links) and add the note to
   its index note (for example `Product/Concepts/Concepts.md`).
5. If the vault is a git repository, the lead commits only the paths it touched, at the latest at each stop:
   `git -C <vault root> add -- <paths> && git -C <vault root> commit -m "vault: <what>" -- <paths>`.
   Never `git add -A` (parallel sessions share the vault). Members never commit in the vault.

## Rules

- **Who writes:** only the lead and the `archivist` (when its brief says so) write the long-term zones. Other agents
  read, and write only their result files in their topic folder of the working state.
- **Never in long-term zones:** internal topic, decision or review ids; review drafts; board state; verdicts about
  colleagues' pull requests. These stay in the working state.
- **Never in the vault at all:** secrets, tokens, passwords, personal data, real user content.
- **Concepts have one copy:** the note in `Product/Concepts/`. The topic folder links to it instead of holding a
  working copy. When the topic is archived, remove `source` lines that point into the working state. A rule that is
  proposed and not decided is marked as proposed.
- **Invariants:** a card's `## Invariants` lists rules a change must never break. The lead quotes them in briefs;
  reviewer and panel treat a violation as a blocker. Add or change one only after the owner confirmed it, with the
  source.
- **Binaries** (screenshots, PDFs, exports, logs) are gitignored. What must stay goes to `Meta/Attachments/`, filed
  by the archivist per its brief.
- **Stale cards are refreshed in batches**, not per merge: on the owner's request or in a retro round, one verifier
  agent per card. Procedure: `references/atlas.md`.
- A finding from `Feature Atlas - Findings.md` that became an issue gets the issue link in that note.

## Keep the Feature Atlas current

- Product PR merged: `atlas.py mark-stale --repo <key> --pr <number>` (needs `gh` and `github` on the repo in the
  profile). Without GitHub: `--range A..B` or `--files <paths>`. `--dry-run` shows what would happen.
- After any manual card change: `atlas.py index` (rewrites `.index/atlas.json`, `Feature Atlas - All Features.md`
  and the area table in `Feature Atlas.md`, and reports broken `depends_on`, duplicate titles, low evidence).
- A new feature has no card: after a large merge, `atlas.py owner <new folder>` says "no card lists this path";
  a card is then written to `${CLAUDE_PLUGIN_ROOT}/CARD_SPEC.md` and checked by a verifier.
- Card format, evidence rules and status lifecycle: `${CLAUDE_PLUGIN_ROOT}/CARD_SPEC.md`. Script details and the
  batch refresh: `references/atlas.md`.
