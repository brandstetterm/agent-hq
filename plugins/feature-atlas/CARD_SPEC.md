# Feature Atlas card spec

The Feature Atlas is one Markdown note ("card") per product feature, grouped in one folder per area, inside the
kb-vault knowledge base at `[kb].atlas_dir`. Readers are the owner and future agent sessions that use the atlas as
their first source about the product. Write in English: plain, precise prose, no marketing language.
Cards are written by an author agent from reader notes (`READER_SPEC.md`) and checked by a verifier; the
`atlas-build` skill runs that pipeline.

## What a feature is

A capability a user, an admin or an operator can observe or use, or a platform mechanism several features depend on
(for example streaming, authentication, background jobs). A card must be explainable in one sentence. Split when two
things have different users, entry points or lifecycles; merge when they are only code-level pieces of one
capability. A typical area has 6 to 20 cards.

## File and title

`<atlas_dir>/<Area>/<Card title>.md`. Titles are specific and unique across the whole product: prefix generic names
with the feature they belong to ("Report Version History", not "Version History"). No characters
`/ \ : * ? " < > | # ^ [ ]` in titles.

## Card template

```markdown
---
type: feature
area: "<Area>"
status: draft              # draft | verified | stale
maturity: live             # live | flagged | partial | legacy | internal
verified: "YYYY-MM-DD"     # day the statements were checked against the code
commits: {web: "abc1234", api: "def5678"}   # short sha per profile repo key the card was checked at
repositories: [web, api]   # profile repo keys
flags: []                  # exact feature-flag names that gate it
roles: []                  # roles or permissions needed
routes: []                 # UI routes, e.g. /settings/billing
endpoints: []              # "METHOD /path" (most important ones, at most 15)
depends_on: []             # card titles or "Area - <Area>" overview notes, as plain strings
code_paths: []             # "<repo key>:<dir/ or file>" that define the feature
tags: [feature-atlas]
---

# <Card title>

> One-sentence summary.

## What it does
Behaviour from the user's (or admin's, operator's) point of view: what they can do and what they see.

## Why it matters
Benefit and who uses it. If the code shows no evidence for who uses it, say so.

## How it works
Ordered steps from entry point to storage and external calls, across all repositories involved. Add a Mermaid
`sequenceDiagram` or `flowchart` when more than three components interact.

## Invariants
Rules a change must never break, one bullet each, with the source (decision, ADR, owner confirmation).
Only the lead adds or changes an invariant, and only after the owner confirmed it. Omit the section when there are none.

## Code map
| Repo | Path:line | Role |
One row per important file or function (5 to 25 rows): the entry list for anyone who wants to read the code.

## Interfaces
Endpoints (method, path, purpose), the client functions that call them, request and response types on both sides,
events, streams, scheduled jobs. Name hand-maintained contracts that must stay in sync across repositories.

## Data
Tables and models, schemas, stores, caches, queues, files; who writes and who reads.

## Dependencies
Other features (Markdown links to their cards), platform mechanisms, external services, libraries that matter.
Also "Used by".

## Configuration and access
Feature flags (exact names, where checked), settings and environment variables, roles and permission checks,
limits and quotas.

## Measurement
Analytics events, tracing, metrics, audit rows that show usage or health. "None found" if none.

## Maturity and known gaps
Live, behind a flag, partial or legacy and why; TODOs, known bugs, inconsistencies, dead code, missing tests,
security-relevant observations (also add these to `Feature Atlas - Findings.md`).

## Open questions
What the code does not answer.

## Not verified
What was not checked (flag values in production, runtime behaviour, …).

## Verification
Written by the verifier: date, commits, "N statements checked, M wrong", and one line per correction.
```

## Evidence rules

- Every factual statement in "How it works", "Interfaces", "Data" and "Configuration and access" carries evidence
  as `<repo key>:<path>:<line>` (or `:<from>-<to>`), path relative to the repository root, in backticks inline or in
  the Code map. `atlas.py index` counts these references; fewer than five is reported as low evidence.
- Open the code for every central claim; notes and earlier cards can be wrong.
- Mark conclusions without direct code evidence as "(inferred)".
- One card per feature across repositories. If only one side exists, say so.
- `code_paths` is what `owner`, `stale` and `mark-stale` match against: list the folders and files that define the
  feature, not shared utilities. Tests, configuration and generated files usually stay out.
- `commits` pins the state the evidence refers to. Older cards may carry one `<repo key>_commit` field per
  repository instead; the script reads both, new cards use `commits`.
- No secrets, tokens, personal data or real user content. Do not invent numbers; usage data is not in the code.

## Links

Plain Markdown links with relative paths: `[Report Export](<../Reports/Report Export.md>)`, area overview
`[Area - Reports](<../Reports/Area - Reports.md>)`. No wiki links. In `depends_on` write the plain title
(`"Report Export"`, `"Area - Reports"`); the script also accepts a Markdown link there.

## Area note

`<atlas_dir>/<Area>/Area - <Area>.md`, where `<Area>` is the area title from `atlas-areas.toml`:

```markdown
---
type: feature-area
area: "<Area>"
status: draft
verified: "YYYY-MM-DD"
tags: [feature-atlas]
---

# Area - <Area>

> Two or three sentences: what this area is and how it fits into the product.

## Features
| Feature | Summary | Maturity | Repos |
(one row per card, first column a Markdown link)

## How the pieces fit together
Short narrative plus a Mermaid `flowchart` of the main components and data flows.

## Dependencies on other areas
| Area | What this area needs from it | Evidence |

## Not carded
Capabilities that got no card, with the reason (internal helper, dead code, …).

## Coverage
Commits read, the reading parts the cards are based on, and files that were not read completely.

## Open questions
```

## Status lifecycle

- `draft`: written, never checked by a verifier. A starting point, not an agreed fact.
- `verified`: a verifier checked at least ten statements against the code at `commits` (all of them if the card has
  fewer) and fixed what was wrong.
  (`active` is accepted as an older spelling.)
- `stale`: files under `code_paths` changed after `commits`. Set by `atlas.py mark-stale`, which also writes
  `stale_since` and `stale_reason`. A refresh sets `status: verified`, new `commits` and `verified`, and removes both
  `stale_*` fields. A feature that no longer exists gets `maturity: legacy` and a note, not a deleted card.
