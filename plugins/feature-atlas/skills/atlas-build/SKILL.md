---
name: atlas-build
description: Generate Feature Atlas cards from the code with an agent pipeline — areas decided by the owner, a deterministic inventory at a pinned commit, a cost card before anything starts, reader agents per reading part, one author and one verifier per area, then findings, index and baseline. Resumable; builds one area per run by default. Use when the owner types /feature-atlas:atlas-build [area], asks to build, extend or rebuild the feature atlas, or wants cards for an area that has none.
---

# atlas-build [area]

Builds or rebuilds the cards of one area (default) or several. It is a large job: tell the owner the cost first and
start nothing before their yes. Progress lives in files, so a rerun continues where the last run stopped.

Paths and commands (run from the project folder):
- `SPEC` = `${CLAUDE_PLUGIN_ROOT}` (pass it to agents as this absolute path; they cannot resolve the variable)
- `inv` = `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/inventory.py`, `atlas` = `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/atlas.py`
- `W` = the build folder, `<project root>/.agent-hq/atlas-build` (scratch, git-ignored by itself; `inv --work DIR`
  moves it, then pass `--work DIR` to every `inv` call)
- `ATLAS` = `<[kb].root>/<[kb].atlas_dir>` from the profile; areas file `ATLAS/atlas-areas.toml`
- Agent briefs: `references/briefs.md`. Areas format: `references/areas.md`. Card format: `SPEC/CARD_SPEC.md`.

## 0. Preconditions and resume

1. `atlas init --dry-run`: no `[kb] root` -> stop, the owner runs `/kb-vault:kb-vault-init` first. Missing atlas
   notes or `atlas_dir` -> run `atlas init` (same as `feature-atlas:feature-atlas-init`).
2. `W/manifest.json` exists -> `inv status [area]`, show the owner the line per area, and continue at its
   "next" step below (read -> author -> verify -> finish). The pinned commits stay unless the owner asks to move them
   (`inv plan --repin`; earlier notes then describe the old commit, so rebuild those areas from the start).

## 1. Areas (first build only, or when the owner wants to change them)

No `ATLAS/atlas-areas.toml`: spawn one agent with the "Area proposal" brief. Show the owner its table and the two
most debatable cuts, then one question card (AskUserQuestion, profile `chat_language`, recommended option first):
"Take these areas" (recommended) / "Change them (say how)" / "Other". Without an answer in this turn stop with
`USER INPUT REQUIRED: atlas areas`. Write the decided file to `ATLAS/atlas-areas.toml` (it is the owner's decision
and is kept with the vault).

## 2. Inventory

`inv plan` pins one commit per repo key, prepares read-only source trees (the checkout when clean and at the pinned
commit, else a detached worktree under `W/src/`), assigns every non-test source file to exactly one area, and cuts
reading parts of at most 16,000 lines (`--cap N` or `[inventory] cap`). Check its output:
- **Unassigned files** (listed by folder): more than a few percent of the lines -> propose glob changes to the owner
  (same question-card rule), update the areas file, run `inv plan` again.
- **Patterns that matched no file**: fix typos; a pattern may be shadowed by an earlier area (first match wins).
- Readers must read from the source trees, never from a working checkout that may change during the build. If the
  owner wants to keep working in a checkout that `plan` used in place, run `inv plan --worktree`.

**Code graph (optional).** If `graphify` is on PATH (`command -v graphify`), build one graph per repo key into the
build folder: `graphify extract <W pinned source of key> --code-only --no-cluster --out W/graph/<key>` (local AST,
no API key, nothing written into the source tree). Readers then use `graphify query/explain/affected` to find callers
outside their part. Without graphify they use grep; it is recommended for large codebases, never required.

## 3. Cost card, then the owner's yes

`inv cost <areas>` gives lines, parts and agents: one reader per part, one author and one verifier per area (an area
with more than 12 cards may get more verifiers in groups of up to 8 cards; say so when it happens). Show the owner:

- per area: lines, parts, agents; total agents and reading waves (at most 4 readers in parallel, or
  `[limits] max_parallel_agents` if lower)
- what it buys: evidence-backed cards with a verifier's count of checked and wrong claims
- the recommendation: **start with one area** (default when no area was given: a mid-sized, well-understood area, so
  the owner can judge card quality before paying for the rest)

One question card: "Start <area> (recommended)" / "All areas" / "Other areas (name them)" / "Not now". Nothing starts
without a yes in this turn; otherwise stop with `USER INPUT REQUIRED: atlas build cost`.

## 4. Readers

For each chosen area, one `general-purpose` agent per part whose notes are not done (`inv status` lists them), at most
4 at a time, with the "Reader" brief. When one returns, its notes file must end with `## File ledger`; if not, run
the reader once more on the same part (it resumes from the notes). A part that fails twice goes to the author as a
gap. Areas can overlap: start the author of area A while readers of area B still run.

## 5. Author

When all parts of an area are done: one `general-purpose` agent with the "Author" brief. It writes the cards
(`status: draft`, `commits` = the pinned short shas from `W/pinned.json`), the area note, and
`W/areas/<slug>/author.json`. Check that every card file it lists exists.

## 6. Verifier

One `general-purpose` agent per area (or per group of up to 8 cards) with the "Verifier" brief. It corrects the cards
in place, sets `status: verified` where they hold, and writes `W/areas/<slug>/verify-<n>.json` with claims checked and
wrong per card plus findings. `inv status` shows when every card of the area has a result.

## 7. Finish an area

1. `inv findings <slug>`: writes the area's section in `Feature Atlas - Findings.md` (cards, claims checked/wrong,
   findings); a rerun replaces it.
2. `atlas index`: rebuilds the index and the area table; fix broken `depends_on` and duplicate titles it reports
   (the author's job on a rerun, or by hand if trivial).
3. `inv baseline`: the first time only, writes the pinned commits as `commits` into `Feature Atlas.md` (cards carry
   their own commits; the baseline is the fallback for stale checks and rename tracking).
4. Report to the owner in a few lines: cards written, verified vs. draft, claims checked and wrong (percent), the
   top findings, invariant candidates the author raised (the owner confirms them, then the lead adds them to
   `## Invariants`), and the next area to build with its cost.
5. If the vault is a git repository, commit only the paths written (`ATLAS/<area title>/`, `atlas-areas.toml`, the
   entry, findings and generated notes), per the kb-vault rules.

When every wanted area is done, `inv clean` removes the source worktrees. `W` (notes, results) stays until the owner
deletes it; it helps a later rebuild but is never committed.

## Rules

- Read-only on product code and checkouts: agents read the pinned source trees only, nobody edits product files or
  moves a checkout.
- Only the author and verifier write cards, only in their area folder; only the lead writes the areas file, the
  Findings note (via `inv findings`), the baseline and invariants.
- Never extrapolate quality from one area to all: report the verifier numbers per area.
