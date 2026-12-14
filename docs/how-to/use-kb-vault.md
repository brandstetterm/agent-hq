# Use kb-vault

How to add the optional long-term knowledge base to a project and how the agent teams use it: install, set up, look
things up, store durable results. Back to the [README](../../README.md).

The work root holds **working state** (boards, topics, drafts) that ends when a topic closes. The vault holds what stays
true afterwards: architecture, decisions, implementation notes, concepts, meeting results, terms. Core agent-hq works
without it. One card per product feature with code evidence is a separate, optional tier on top of the vault: see
[Build a feature atlas](build-a-feature-atlas.md).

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
| `Meetings/` | Results of conversations (`YYYY-MM-DD - Topic.md`) |
| `Glossary/` | Terms and abbreviations |
| `Meta/` | `Knowledge Base Guide.md`, note `Templates/`, `Attachments/` for binaries that must stay |
| `[work] root` | Working state of the agent teams, not long-term knowledge |

With the feature-atlas plugin, `Product/Feature Atlas/` (`[kb] atlas_dir`) holds the feature cards.

Entry note: `Home.md`. Every durable note has frontmatter `type`, `status`, `updated`, and `verified` for technical
statements. Links are plain Markdown links, never wiki links.

## Look things up

```bash
python3 <path to kb-vault>/scripts/vault.py find <terms> [--limit N] [--work]
```

Inside Claude Code you rarely type it: the `kb-vault:kb-vault` skill does, whenever you ask how something works or why
it was decided. `find` lists every note that contains all terms, best first, with its `type`, `status`, `verified` and
`updated`. It skips the work root (unless `--work`), `Meta/Templates/`, hidden folders and the folders in
`[kb] exclude`.

How far to trust a note: `status: active` with a recent `verified` date → use it. `seed` or `draft` → a starting
point, not an agreed fact. `stale` → orientation only; check the statement in the code.

## How the leads use it

When the `kb-vault:kb-vault` skill is available, the loop picks it up without extra configuration:

| Phase | Who | What happens |
|-------|-----|--------------|
| Intake | lead | `find` for the topic; related concepts, ADRs and notes go into the briefs as "Known from the vault" |
| Research | researcher | The vault is its first source; it names the notes it used |
| Review | reviewer, expert panel | A rule from an ADR or concept quoted in the brief is checked like a requirement |
| Issue writing | issue-writer | Terms from the glossary, rules from the product notes |
| Close | archivist | Writes the durable results the brief lists into the long-term zones (decisions as ADRs, pitfalls as implementation notes, concept updates) before the topic folder is removed |

Rules the leads follow: only the lead and the archivist write long-term zones; no topic IDs, review drafts or verdicts
about colleagues' PRs there; nothing secret or personal anywhere in the vault. If the vault is a git repository, the
lead commits only the paths it touched.

## Open it in Obsidian

The vault, and the work root inside it, is a plain Markdown folder that works as an [Obsidian](https://obsidian.md)
vault without plugins: open the vault folder (for example `notes/`) with "Open folder as vault". Links are relative
Markdown links with angle brackets (`[Request flow](<../Architecture/Request flow.md>)`), so they work in Obsidian,
on GitHub and in any editor. Obsidian's workspace files are git-ignored.

## Updating from kb-vault 0.1

kb-vault 0.2 no longer contains the feature atlas. Projects with an atlas install the feature-atlas plugin; it reads
the existing cards, `[kb] atlas_dir` and the entry note unchanged. `atlas.py` moved to the feature-atlas plugin;
the note search is now `vault.py find`.

## Related

- [Build a feature atlas](build-a-feature-atlas.md)
- [Customize for a project](customize-for-a-project.md)
- [Profile reference → `[kb]`](../reference/profile.md#kb-kb-vault-and-feature-atlas-plugins)
