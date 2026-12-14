---
type: index
status: active
commits: {}   # baseline: commit per repo key the atlas was first written at, e.g. {web: "abc1234"}
---

# Feature Atlas

Every product feature as one card: what it does, how it works, what it depends on and where it lives in the code.
Each card carries evidence as `repo:path:line` and the commit per repository it was checked at.

- All cards as one table: [Feature Atlas - All Features](<Feature Atlas - All Features.md>) (generated)
- Things verifiers found that a person should look at: [Feature Atlas - Findings](<Feature Atlas - Findings.md>)

Layout: one folder per area, `<Area>/<Card title>.md`, plus an overview note `<Area>/Area - <Area>.md`.
Status: `draft` (never checked), `verified` (checked by a verifier against the code), `stale` (code under the card's
`code_paths` changed since its commit; read for orientation, check statements in the current code).

## Areas

The table between the markers is rewritten by `atlas.py index`.

<!-- atlas:areas:start -->
| Area | Cards | Verified | Stale | Draft |
|---|---:|---:|---:|---:|
<!-- atlas:areas:end -->
