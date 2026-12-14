# Use kb-vault

How to add the optional long-term knowledge base to a project and how the agent teams use it: install, set up, look
things up in the feature atlas, keep it current. Back to the [README](../../README.md).

The work root holds **working state** (boards, topics, drafts) that ends when a topic closes. The vault holds what stays
true afterwards: architecture, decisions, implementation notes, concepts, and a **feature atlas** with one card per
product feature, including the code evidence, dependencies and invariants. Core agent-hq works without it.

When sources disagree: code wins over the vault, the vault wins over the work root.

## Install and set up

1. Install the plugin next to the core (it depends on `agent-hq`):

   ```bash
   claude plugin install kb-vault@agent-hq --scope project
   ```

2. Start a new Claude session in the project and run:

   ```text
   /kb-vault:kb-vault-init
   ```

   It needs an existing `.agent-hq/profile.toml` (run `/agent-hq:init` first). If the profile has no `[kb]` section,
   it asks where the vault should live. The recommendation is the folder that contains the work root (work root
   `notes/work` → vault `notes`), so the vault and the work notes open as one Obsidian vault.

3. It previews, then applies: appends `[kb]` to the profile, copies the vault skeleton into the vault folder (skipping
   every existing file), and merges missing lines into the vault's `.gitignore`:

   ```toml
   [kb]                             # kb-vault plugin
   root = "notes"
   atlas_dir = "Product/Feature Atlas"
   ```

4. It reports whether the vault is in a git repository and offers `git init` if not; it does not run it unasked.

Re-running `/kb-vault:kb-vault-init` is safe. Do it after a plugin update to pick up new template files.

## The zones

| Zone | Content |
|------|---------|
| `Inbox/` | Unsorted findings; file them later |
| `Architecture/` | How the system fits together, data flows, cross-repo contracts |
| `Decisions/` | ADRs (`ADR-NNN - Short title.md`), decisions with real alternatives |
| `Implementation Notes/` | Technical particulars, pitfalls, workarounds |
| `Product/` | Product rules; `Product/Concepts/` for concepts and proposals |
| `Product/Feature Atlas/` (`[kb] atlas_dir`) | One card per feature, `<Area>/<Card title>.md` |
| `Meetings/` | Results of conversations (`YYYY-MM-DD - Topic.md`) |
| `Glossary/` | Terms and abbreviations |
| `Meta/` | `Knowledge Base Guide.md`, note `Templates/`, `Attachments/` for binaries that must stay |
| `[work] root` | Working state of the agent teams, not long-term knowledge |

Entry note: `Home.md`. Every durable note has frontmatter `type`, `status`, `updated`, and `verified` for technical
statements. Links are plain Markdown links, never wiki links.

## Look things up

All commands run from the project folder:

```bash
python3 <path to kb-vault>/scripts/atlas.py <command>
```

Inside Claude Code you rarely type them: the `kb-vault:kb-vault` skill does, whenever you ask how a feature works or
what a change affects.

| Question | Command |
|----------|---------|
| What do we know about X? | `atlas.py find <terms>` — cards and other notes, skipping the work root. `--work` includes it; `--cards-only`, `--notes-only`, `--area A`, `--limit N`, `--no-stale` |
| Which feature does this file belong to? | `atlas.py owner <path>...` — accepts `key:path`, `<repo folder>/path` or absolute paths |
| What does a feature depend on, and what depends on it? | `atlas.py deps "<card title>"` |
| Which cards describe old code? | `atlas.py stale [titles] [--area A] [--fetch]` — compares each card's commit with `<remote>/<base>` |
| Which cards are not verified? | `atlas.py marked` |

How far to trust a card: `status: verified` and "code unchanged" → use it. `status: stale` or "CODE CHANGED since
card" → orientation only; check the statement in the code. `status: draft` → a starting point, not an agreed fact.

## Keep the atlas current

| When | Command |
|------|---------|
| A product PR was merged | `atlas.py mark-stale --repo <key> --pr <number>` (needs `gh` and `github` on the repo). Without GitHub: `--range A..B` or `--files <paths>`. `--reason T`, `--dry-run` |
| After editing a card by hand | `atlas.py index` — rebuilds `.index/atlas.json`, `Feature Atlas - All Features.md` and the area table, and reports broken dependencies, duplicate titles and thin evidence |
| `owner <new folder>` says no card lists it | A new card, written by an agent to the card spec (`CARD_SPEC.md` in the plugin) and checked by a verifier |

Stale cards are refreshed in batches (on your request or in a retro), one verifier agent per card, not after every
merge. Building a first atlas is a separate job; ask the lead to follow "Building an atlas from scratch" in the
skill's `references/atlas.md`.

## How the leads use it

When the `kb-vault:kb-vault` skill is available, the loop picks it up without extra configuration:

| Phase | Who | What happens |
|-------|-----|--------------|
| Intake | lead | `find`, `owner`, `deps` for the topic; affected cards with their stale state, concepts, ADRs and their `## Invariants` go into the briefs as "Known from the vault" |
| Research | researcher | The vault is its first source; it names the cards it used and whether they were stale |
| Review | reviewer, expert panel | A violated invariant from the brief is a blocker |
| PR review | pr-reviewer | `owner <changed files>` → affected features, dependencies, known findings |
| Issue writing | issue-writer | Terms, routes and paths from the cards |
| Merge detected | lead | `mark-stale --repo <key> --pr <n>`, before metrics and archiving; no agent needed |
| Close | archivist | Writes the durable results the brief lists into the long-term zones (decisions as ADRs, pitfalls as implementation notes, concept updates) before the topic folder is removed |

Rules the leads follow: only the lead and the archivist write long-term zones; no topic IDs, review drafts or verdicts
about colleagues' PRs there; invariants change only after you confirm them; nothing secret or personal anywhere in the
vault. If the vault is a git repository, the lead commits only the paths it touched.

## Open it in Obsidian

The vault, and the work root inside it, is a plain Markdown folder that works as an [Obsidian](https://obsidian.md)
vault without plugins: open the vault folder (for example `notes/`) with "Open folder as vault". Links are relative
Markdown links with angle brackets (`[Request flow](<../Architecture/Request flow.md>)`), so they work in Obsidian,
on GitHub and in any editor. Obsidian's workspace files and the generated `.index/` are git-ignored.

## Related

- [Customize for a project](customize-for-a-project.md)
- [Profile reference → `[kb]`](../reference/profile.md#kb-only-with-the-kb-vault-plugin)
