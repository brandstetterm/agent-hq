---
type: guide
status: active
---

# Knowledge Base Guide

## Flow

`Capture -> Clarify -> Connect -> Maintain`

1. **Capture:** new information goes to `Inbox/` without friction.
2. **Clarify:** separate fact, decision, assumption and open question.
3. **Connect:** move the note to its zone and link related notes.
4. **Maintain:** update the existing note instead of writing a second one.

## Two kinds of notes

- **Long-term knowledge** (all zones of this vault): what stays true after a piece of work is closed.
- **Working state** (the agent teams' work folder, `[work].root` in the project profile, often inside this vault):
  boards, topics, decision logs, review verdicts, timelogs. Internal ids, review drafts and verdicts about
  colleagues' pull requests stay there and never appear in long-term notes. `vault.py find` skips it unless `--work`.

## Where a note goes

| Content | Zone |
|---|---|
| Unclear, not yet sorted | `Inbox` |
| How the system fits together, data flow | `Architecture` |
| Decision with alternatives | `Decisions` (ADR) |
| Concrete technical particular | `Implementation Notes` |
| User need or product rule | `Product` |
| Feature description with code evidence | `Product/Feature Atlas` (only with the feature-atlas plugin; cards are written and checked by agents) |
| Concept or proposal | `Product/Concepts` (`type: concept`, `version`, row in `Concepts.md`) |
| Result of a conversation | `Meetings` |
| Term or abbreviation | `Glossary` |
| Image or document a note needs | `Meta/Attachments` |

## Frontmatter

Every durable note has `type`, `status` and `updated: YYYY-MM-DD`; technical statements also `verified: YYYY-MM-DD`
(the day they were checked against the code). Name the source: `repo:path:line`, pull request, issue, document or
conversation.

Status values: `seed` (starting point, not checked), `draft` (in progress), `active` (current and usable),
`stale` (probably outdated, check before use), `archived` (history only). Feature Atlas cards (feature-atlas
plugin) use `draft | verified | stale`.

## Naming

- Durable subject note: clear, timeless title, e.g. `Request retry policy.md`
- Decision: `ADR-NNN - Short title.md`
- Meeting: `YYYY-MM-DD - Topic.md`
- Inbox note: descriptive working title; rename when it is filed

## Links

Plain Markdown links with relative paths, e.g. `[Request flow](<../Architecture/Request flow.md>)`. The angle
brackets allow spaces in paths. No wiki links.

## Never in the vault

Secrets, tokens, passwords, personal data, real user content.

## Quality bar

A durable note answers: What is the key point? Why does it matter? For which state is it true (`verified`)? Where
does it come from? Which notes are related? What is still open?
