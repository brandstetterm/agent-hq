# Build a feature atlas

How to give the agent teams a checked map of the product: one card per feature with code evidence, dependencies and
invariants, built by an agent pipeline and kept current after merges. Back to the [README](../../README.md).

## Why a feature atlas

Without it, every agent re-learns the product from the code in every task: the researcher greps, the reviewer guesses
what else a change touches, and what one session found is gone in the next. With it, agents start from checked
knowledge and go to the code for the details.

1. **Impact before the change.** At intake the lead runs `owner` (which feature owns these files) and `deps` (what
   depends on that feature) and puts the affected cards into the briefs, so research, design and review know the blast
   radius from the start.
2. **Invariants.** A card records the rules a change must never break, for example "the client and server checksum
   functions must produce identical keys". The lead quotes them in briefs; reviewer and expert panel treat a violation
   as a blocker. Invariants are added only after the owner confirmed them.
3. **Evidence and stale marking, so agents know when to trust a card.** Every statement carries `repo:path:line` and
   the commit it was checked at; after a merge the lead marks the cards whose code changed as stale. Cards are not
   trusted blindly: in a real run, verifiers found between 2 and 19 % of the claims in draft cards wrong per area
   (about 11 % overall, 8,500 claims checked). That is why verification is part of the build, not an optional extra.
4. **Faster, cheaper research.** Starting at the card instead of a repository-wide search should cut the reading a
   researcher does per topic. This is expected, not measured yet.
5. **For people.** Onboarding, "how does X work", writing issues with the right terms, routes and paths, and PR reviews
   that know which features a diff touches.

### Worth it when

- the product is large or long-lived, so the same questions come back;
- several repositories share contracts (API types, vocabularies, checksums) that must stay in sync;
- several people, or many agent sessions, work on it;
- many features interact, so a change in one breaks another.

### Not worth it when

- the project is small, a prototype, or about to be rewritten;
- one research pass over the code answers most questions anyway.

## Install

The atlas lives inside the kb-vault knowledge base, so set that up first ([Use kb-vault](use-kb-vault.md)):

```bash
claude plugin install kb-vault@agent-hq --scope project
claude plugin install feature-atlas@agent-hq --scope project
```

Then, in a new Claude session in the project:

```text
/kb-vault:kb-vault-init          # once: the vault and [kb] root
/feature-atlas:feature-atlas-init   # adds [kb] atlas_dir and the atlas entry and findings notes
/feature-atlas:atlas-build       # generates cards, one area per run; shows the cost first
```

`feature-atlas-init` is idempotent and `atlas-build` runs it itself when the atlas notes are missing.

```toml
[kb]
root = "notes"                       # kb-vault
atlas_dir = "Product/Feature Atlas"  # feature-atlas (default)
```

## What it costs

The build is the expensive part; lookups and upkeep are cheap scripts. Cost scales with the lines of source code
read. `inventory.py` cuts each area into reading parts of at most 16,000 lines; then:

| Agent | How many | What it does |
|-------|----------|--------------|
| reader | one per reading part, at most 4 in parallel | reads every file of its part, writes notes with evidence |
| author | one per area | turns the notes into cards and an area note |
| verifier | one per area (more, in groups of up to 8 cards, for large areas) | checks every card's claims against the code and corrects them |

For orientation: a real run over about 870,000 lines in 20 areas needed 70 reading parts and about 125 agents. Before
anything starts, `atlas-build` shows a cost card with lines, parts and agents for the chosen areas and waits for your
yes. It recommends starting with **one area**, so you can judge the card quality before paying for the rest.

**graphify (optional).** If the [graphify](https://github.com/Graphify-Labs/graphify) CLI (PyPI package `graphifyy`)
is on the PATH, the build creates one code graph per repository in the build folder (local AST extraction, no API key)
and readers use `graphify query`, `explain` and `affected` to find callers outside their part. It helps most on large
codebases; it is never required, readers fall back to grep.

## The build flow

`/feature-atlas:atlas-build [area]` runs these steps. Progress lives in files, so a rerun continues where the last one
stopped (`inventory.py status` shows the next step per area).

1. **Areas.** An agent proposes areas from the folder structure and the entry points (routes, endpoints, jobs). You
   decide on a question card. The result is `atlas-areas.toml` in the atlas folder: per area a slug, a title, and
   glob patterns per repo key; the first matching area wins. Format: the skill's `references/areas.md`.
2. **Inventory.** `inventory.py plan` pins one commit per repository, reads from a read-only `git worktree` at that
   commit (or from the checkout itself when it is clean and at that commit, never from copies), assigns every
   non-test source file to exactly one area, cuts the reading parts, and reports unassigned files by folder.
3. **Cost card.** Lines, parts, agents; start only after your yes.
4. **Readers.** One per part, following `READER_SPEC.md`: read every file completely, evidence `repo:path:line` for
   every statement, notes written incrementally (an interrupted reader resumes from its notes).
5. **Author.** One per area, writes the cards to `CARD_SPEC.md` (`status: draft`, the pinned commits), the area note,
   and lists invariant candidates for you to confirm.
6. **Verifier.** One per area, checks at least ten claims per card against the code, corrects the card, sets
   `status: verified` where it holds, and records claims checked and wrong. `inventory.py findings <area>` writes them
   with the verifier's findings into `Feature Atlas - Findings.md`.
7. **Finish.** `atlas.py index` rebuilds the index and the area table; the first build writes the baseline `commits`
   into `Feature Atlas.md` (`inventory.py baseline`). The lead reports cards, verifier numbers, top findings and the
   next area with its cost.

The build folder (`.agent-hq/atlas-build/` in the project root, git-ignored by itself) holds the pinned commits,
manifest, reading parts, reader notes and results. `inventory.py clean` removes its source worktrees when you are done.

## Upkeep

| When | What |
|------|------|
| A product PR was merged | `atlas.py mark-stale --repo <key> --pr <number>`; the lead does it when it detects the merge. Without GitHub: `--range A..B` or `--files <paths>` |
| You edited a card by hand | `atlas.py index` |
| `owner <new folder>` says no card lists it | rerun `atlas-build <area>` for the area the folder falls into, or have one card written and verified |
| Many cards are stale | refresh in a batch (on your request or in a retro): one verifier per card or small group, then `atlas.py index` |

Lookups for people and agents: `atlas.py find <terms>` (cards), `owner <paths>`, `deps "<card>"`, `stale`, `marked`.
The `feature-atlas:feature-atlas` skill runs them when you ask how a feature works or what a change affects.

## Trust levels

| Card state | Use it as |
|------------|-----------|
| `status: verified`, code unchanged since its commit | fact; cite the card |
| `status: stale`, or "CODE CHANGED since card" | orientation; check the statements you rely on in the code |
| `status: draft` | a starting point, not an agreed fact |
| statement marked "(inferred)" or "(unverified)" | a hint without code evidence |

Production flag values, runtime behaviour and usage numbers are never in the atlas.

## Related

- [Use kb-vault](use-kb-vault.md)
- [Profile reference → `[kb]`](../reference/profile.md#kb-kb-vault-and-feature-atlas-plugins)
