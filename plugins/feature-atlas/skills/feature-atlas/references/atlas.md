# Feature Atlas: structure, script and upkeep

## Where things are

- Cards: `<vault>/<atlas_dir>/<Area>/<Card title>.md`, one per feature; area overview `<Area>/Area - <Area>.md`.
- Atlas root notes: `Feature Atlas.md` (entry note; its frontmatter `commits` is the baseline per repo key, and the
  area table between the `atlas:areas` markers is generated), `Feature Atlas - All Features.md` (generated),
  `Feature Atlas - Findings.md` (written by verifiers and the lead).
- Index: `<vault>/<atlas_dir>/.index/atlas.json` (gitignored, rebuilt by `atlas.py index` and after `mark-stale`):
  every card with title, area, status, maturity, summary, routes, endpoints, flags, depends_on, code_paths, commits,
  evidence count, path. For tools and dashboards; commands read the cards directly, so a missing index is harmless.
- Areas: `<vault>/<atlas_dir>/atlas-areas.toml` (area slug, title, globs per repo key), written by the `atlas-build`
  skill and read by `inventory.py`; it also decides which area a new folder belongs to on a rebuild.
- Card format: `${CLAUDE_PLUGIN_ROOT}/CARD_SPEC.md`.

## Configuration (profile)

```toml
[kb]
root = "notes"                       # vault root, relative to the project root (kb-vault plugin)
atlas_dir = "Product/Feature Atlas"  # inside the vault (feature-atlas plugin; this is also the default)

[[repos]]                            # code_paths and commits use these keys
key = "web"
path = "web"
base = "main"                        # stale checks compare with <remote>/<base>, else local <base>
github = "example-org/web"           # needed for mark-stale --pr
remote = "origin"                    # optional, default origin
```

`find` searches the cards only (title, summary, routes, endpoints, flags, code paths, area). Other vault notes are
found with the kb-vault skill's `find`.

## What the script knows and does not know

- `owner` matches a path against `code_paths` ("covers" = the path lies under a code path; "lies inside it" = a code
  path lies under the given folder). A file moved since the atlas was written is looked up under its old path (git
  rename detection from the baseline commit, else the oldest commit a card names).
- `deps` reads `depends_on`. Cross-area dependencies are often written as the other area's overview note, so
  "Used by" is a lower bound.
- `stale` diffs each code path between the card's commit for that repo (fallback: baseline) and `<remote>/<base>` of
  the local clone as last fetched. `--fetch` updates the clones first. "unknown" means no commit or no head was found.
- `mark-stale --pr` takes the files from `gh pr view` plus the merge commit's diff (to catch old paths of moved
  files), marks only cards whose code paths cover a changed file, and skips cards written after the merge.

## Refreshing stale cards (batch)

On the owner's request or in a retro round, not after every merge.

1. `atlas.py marked` lists the cards; group them by area. `atlas.py stale <title>` shows the changed files per card.
2. One verifier agent per card (or per small group in one area), read-only on product code, writing only its card.
   Brief: read `${CLAUDE_PLUGIN_ROOT}/CARD_SPEC.md`; read the code under the card's `code_paths` at the head
   (`git -C <repo> show <ref>:<path>`, `git -C <repo> grep -n <pattern> <ref>`, no checkout); follow moved files;
   correct statements, evidence lines and `code_paths`; rewrite `## Verification` with what was checked (at least ten
   statements) and what was wrong; set `commits` to the short sha per repo, `verified` to today,
   `status: verified`; delete `stale_since` and `stale_reason`. A feature that no longer exists gets
   `maturity: legacy` and a note, not a deleted card. Do not touch `## Invariants` beyond reporting conflicts.
3. The lead runs `atlas.py index`, then `atlas.py stale` to confirm the refreshed cards are clean, reviews the
   verifiers' findings for `Feature Atlas - Findings.md`, and commits the touched card paths.
4. New features: `atlas.py owner <new folder>` reporting "no card" means a card has to be written (card spec, then a
   verifier).

## Building an atlas from scratch

The `feature-atlas:atlas-build` skill: areas -> inventory -> cost card -> readers -> one author and one verifier per
area -> findings, index, baseline. It is resumable and builds one area at a time by default.
