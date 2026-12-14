---
name: kb-vault
description: Look up and maintain the project's long-term knowledge base vault — architecture notes, concepts, ADRs, implementation notes, meeting results and glossary. Use before answering how something in the product works or why it was decided, when briefing agents at intake, and when durable results of a topic should be stored in the vault (archivist routing). For feature cards (which feature a file belongs to, what depends on it, stale cards) use the feature-atlas skill if that plugin is installed.
---

# Knowledge base vault

The vault (`[kb].root` in `.agent-hq/profile.toml`) holds **long-term knowledge**: what stays true after a piece of
work is closed. The agent teams' **working state** (`[work].root`: boards, topics, verdicts, timelogs) usually sits
inside the vault but is a different zone with different rules. When sources disagree: code wins over the vault, the
vault wins over the working state. Zone layout and routing: `references/zones.md`.
Set it up with the `kb-vault:kb-vault-init` skill.

Lookups: `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/vault.py find <terms>` from the project folder (it finds the profile
by walking up; `--profile PATH` overrides). Below, `vault.py` stands for that call.

## Look something up

| Question | Command |
|---|---|
| What do we know about X? | `vault.py find <terms>` — every vault note that contains all terms, best first; skips the working state, `Meta/Templates/`, hidden folders and `[kb].exclude`. `--work` includes the working state, `--limit N` (default 8) |
| How does feature X work, which feature owns this file, what depends on it? | the `feature-atlas:feature-atlas` skill, if the feature-atlas plugin is installed |

Then read only the two or three notes that fit. A note's frontmatter says how far to trust it: `status: active` with
a recent `verified` date is current; `seed` and `draft` are starting points, not agreed facts; `stale` describes an
older state, so check the statements you rely on in the current code and say that you did.

## Where it plugs into the agent-hq loop

| Phase | Who | What |
|---|---|---|
| Intake | lead | `find` -> concepts, ADRs, architecture and implementation notes go into the brief as "Known from the vault" (with the feature atlas: also affected cards and their `## Invariants`) |
| Research | researcher | Vault is source one (`find` without `--work`; earlier topics only via `--work` when the brief says so); names the notes it used |
| Review | reviewer, expert panel | A rule from an ADR or concept quoted in the brief is checked like a requirement |
| Issue writing | issue-writer | Terms from `Glossary/`, rules from `Product/` |
| Close | archivist | Durable results go into the long-term zones as the brief says (routing table in `references/zones.md`), before the topic folder is removed |

## Store something

1. Search first (`find`). Update the existing note when one covers the subject; never write a second copy.
2. File it by `references/zones.md` (inbox if unclear). Start from the vault's `Meta/Templates/`.
3. Frontmatter `type`, `status`, `updated`, and `verified` for technical statements. Name the source
   (`repo:path:line`, PR, issue, document). Separate fact, decision, assumption and open question.
4. Link related notes with plain Markdown links (`[Title](<../Zone/Title.md>)`, no wiki links) and add the note to
   its index note (for example `Product/Concepts/Concepts.md`).
5. If the vault is a git repository, the lead commits only the paths it touched, at the latest at each stop:
   `git -C <vault root> add -- <paths> && git -C <vault root> commit -m "vault: <what>" -- <paths>`.
   Never `git add -A` (parallel sessions share the vault). Members never commit in the vault.

## Rules

- **Who writes:** only the lead and the `archivist` (when its brief says so) write the long-term zones. Other agents
  read, and write only their result files in their topic folder of the working state.
- **Never in long-term zones:** internal topic, decision or review ids; review drafts; board state; verdicts about
  colleagues' pull requests. These stay in the working state.
- **Never in the vault at all:** secrets, tokens, passwords, personal data, real user content.
- **Concepts have one copy:** the note in `Product/Concepts/`. The topic folder links to it instead of holding a
  working copy. When the topic is archived, remove `source` lines that point into the working state. A rule that is
  proposed and not decided is marked as proposed.
- **Binaries** (screenshots, PDFs, exports, logs) are gitignored. What must stay goes to `Meta/Attachments/`, filed
  by the archivist per its brief.
- The Feature Atlas folder (`[kb].atlas_dir`), if present, belongs to the feature-atlas plugin: write cards only as
  its skills say.
