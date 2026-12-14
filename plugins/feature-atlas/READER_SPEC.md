# Feature Atlas reader spec

You read one **reading part** of the product's code completely and write evidence-backed notes. A later agent (the
author) turns the notes of all parts of your area into feature cards (`CARD_SPEC.md`), so anything you do not write
down is lost. A verifier checks the cards against the code afterwards; wrong notes become wrong cards first.

## Where things are

Your brief names the build folder `W` (`<project root>/.agent-hq/atlas-build` unless the brief says otherwise),
your area and your part id.

- Your file list: `W/parts/<part id>.txt`, one line per file: `<line count><TAB><repo key>:<path>`.
- Source trees: `W/pinned.json` -> `repos.<key>.source` is the folder where `<key>:<path>` lives, a read-only checkout
  or worktree at the pinned commit (`repos.<key>.commit`). Read files there, never in another checkout of the repo:
  that may be on a different branch.
- All areas and parts: `W/manifest.json`. Areas and their globs: `atlas-areas.toml` in the atlas folder.
- Code graph (optional, only if the brief says it exists): `W/graph/<key>/graphify-out/graph.json`. Use
  `graphify query "<question>" --graph <file>`, `graphify explain "<symbol>" --graph <file>` and
  `graphify affected "<symbol>" --graph <file>` to find callers and dependencies outside your part. Without a graph,
  use `grep -rn` in the source trees. The graph is a pointer, not evidence: open the file it names.

## Rules

1. **Read every file in your list from first to last line.** Read long files in chunks. Do not sample, do not rely
   on file names. Tests are not in your list; you may open the tests of a module when its behaviour is unclear.
2. **Write notes incrementally.** After each folder, or after about 3,000 lines read, append to your notes file before
   you read on. Your context may be compacted; the notes file is your memory.
3. **Evidence for every statement:** `<repo key>:<path>:<line>` (or `:<from>-<to>`), path exactly as in your file
   list, e.g. `api:app/billing/service.py:120`.
4. Facts only. Mark anything you conclude without direct code evidence as `(inferred)`.
5. You may read files outside your part to understand a call, but do not document other parts in depth; name the
   dependency (path, and the area if you know it) and move on.
6. Read-only on the source trees. Write only your notes file. No network, no `gh`, no git command that changes
   anything.
7. Never copy secrets, tokens, personal data or real user content into the notes.

## Resuming

If your notes file already exists, an earlier reader was interrupted. Read it first, work out which files of your list
it already covers (a ledger row, or capabilities with evidence from that file), keep that content, and continue with
the files that are not covered. Do not start over and do not delete earlier notes; correct them where you see they are
wrong. The ledger must still list every file, with Read = `full (earlier reader)` for files you did not re-read.

## Notes file

Path: `W/notes/<area slug>/<part id>.md`. English. The `## File ledger` section is written last: its presence marks the
part as done for `inventory.py status`.

```markdown
# <part id>
Scope: <one paragraph: which folders, what this part is about>

## Capabilities
### <capability name>
- What it does (for a user, an admin or another module):
- How it works (ordered steps, from entry point to storage or external call):
- Entry points: UI routes and components, HTTP endpoints (method + path), scheduled jobs, workers, events, CLI
- Data: tables and models, schemas, stores, caches, queues, files
- Depends on: internal modules (path), other areas, external services
- Used by: who calls this (if seen)
- Configuration: settings and environment variables, feature flags (exact names), roles and permission checks
- Limits and edge cases: quotas, timeouts, validation rules, error handling, fallbacks
- Telemetry: analytics events, tracing, metrics, audit rows
- Maturity signals: flag-gated, legacy, deprecated, TODO/FIXME, dead code, API versions
- Evidence: list of `<key>:<path>:<line>`
(repeat for every capability; a capability is anything a user, admin or other module can observe or call)

## Cross-boundary contracts
Calls between repositories seen in this part: URL, method, request and response type names, the counterpart file if
you found it. Shared vocabularies that must stay in sync on both sides (enums, type names, checksum keys): these are
invariant candidates for the cards.

## Surprises and risks
Inconsistencies, duplicated logic, dead paths, security-relevant observations, code that contradicts its names or docs.

## File ledger
| File | Lines | Read | Purpose (one line) |
One row per file in your list. Read = `full`, or `partial: <reason>` if you could not read it completely.
```

Be specific and complete rather than short. Typical length: 300 to 900 lines of notes for a part of 16,000 lines.

## Result

Return in a few lines: the notes path, the capabilities you documented (name and one sentence each), files in your
list, files read completely, files read partially with the reason, and the other areas this part depends on.
