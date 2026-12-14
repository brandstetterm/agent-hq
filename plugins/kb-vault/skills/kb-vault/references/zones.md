# Vault zones

The default layout scaffolded by `kb-vault-init` (`templates/vault/`). Projects may rename zones; then follow the
vault's own `Meta/Knowledge Base Guide.md`.

| Zone | Content | File name |
|---|---|---|
| `Inbox/` | Unclear or unsorted findings; clarify, file and delete later | descriptive working title |
| `Architecture/` | How the system fits together, data flows, cross-repo contracts | timeless subject title |
| `Decisions/` | Decisions with real alternatives (ADRs); superseded ones stay with `status: superseded` | `ADR-NNN - Short title.md` |
| `Implementation Notes/` | Concrete technical particulars, pitfalls, workarounds | timeless subject title |
| `Product/` | User needs, product rules | subject title |
| `Product/Concepts/` | Concepts and proposals: `type: concept`, `status: draft\|active`, `version`; row in `Concepts.md` | concept title |
| `Product/Feature Atlas/` (`[kb].atlas_dir`) | Only with the feature-atlas plugin: one card per feature, written and refreshed by its skills | `<Area>/<Card title>.md` |
| `Meetings/` | Results of conversations: decisions, open questions, follow-ups | `YYYY-MM-DD - Topic.md` |
| `Glossary/` | Terms and abbreviations | the term |
| `Meta/` | Knowledge Base Guide, `Templates/`, `Attachments/` (binaries that must stay) | — |
| `[work].root` (often inside the vault) | Working state of the agent teams; not long-term knowledge | managed by agent-hq |

## Frontmatter

- Every durable note: `type`, `status`, `updated: YYYY-MM-DD`.
- Technical statements: `verified: YYYY-MM-DD` (the day they were checked against the code) and the source.
- Status values for notes: `seed`, `draft`, `active`, `stale`, `archived`. Cards: `draft`, `verified`, `stale`.

## What goes where when a topic closes (archivist brief)

| Result of the topic | Long-term home |
|---|---|
| Decision with alternatives the owner took | new ADR in `Decisions/` |
| Non-obvious mechanism or pitfall found while building | `Implementation Notes/` |
| Concept that was agreed or changed | update the single note in `Product/Concepts/` |
| New or changed invariant the owner confirmed | `## Invariants` of the feature card (lead only; feature-atlas plugin), else the concept or ADR it belongs to |
| Diagram or screenshot a note depends on | `Meta/Attachments/`, linked from that note |
| Review verdicts, ids, board state, drafts | stay in the working state (archive), never here |

## Links

Plain Markdown links with relative paths and angle brackets so spaces work:
`[Request flow](<../Architecture/Request flow.md>)`. No wiki links. Obsidian and any Markdown viewer render them.
