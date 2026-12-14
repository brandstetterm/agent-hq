---
name: feature-atlas-init
description: Set up the Feature Atlas for this project — adds atlas_dir to the [kb] section of .agent-hq/profile.toml if it is missing and scaffolds the atlas entry note, findings note and .gitignore inside the vault without overwriting anything. Idempotent; safe to run again after a plugin update. Needs the kb-vault knowledge base. Use when the owner types /feature-atlas:feature-atlas-init or asks to set up the feature atlas. Building the cards is the atlas-build skill.
---

# feature-atlas init

Script: `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/atlas.py` (below `atlas.py`), run from the project folder.

1. **Profile and vault.** Read `.agent-hq/profile.toml` (walk up from the current folder). No profile: tell the owner
   to run the agent-hq init skill first. No `[kb]` with `root`: tell the owner to run `/kb-vault:kb-vault-init` first
   and stop.
2. **atlas_dir present:** keep it, go to step 4.
3. **atlas_dir missing:** the default `Product/Feature Atlas` fits the kb-vault layout. Ask only if the vault already
   has a folder that looks like an atlas elsewhere, or the owner said so (AskUserQuestion, in the profile's
   `chat_language`, recommended option first): default (recommended); the existing folder; "Other".
4. **Preview:** `atlas.py init [--atlas-dir <dir>] --dry-run`.
5. **Apply:** `atlas.py init [--atlas-dir <dir>]`. It inserts `atlas_dir` under `[kb]` only when missing, copies
   `templates/atlas/**` into the atlas folder skipping every existing file, and merges missing lines into an existing
   atlas `.gitignore` (the generated `.index/` stays local).
6. **Report** in two to four lines: atlas path, files created vs. kept, whether `atlas-areas.toml` exists. If there
   are no cards yet, offer `/feature-atlas:atlas-build` and say it is a separate, costlier run with its own cost card
   before anything starts. Do not start it from here.

Never overwrite or delete vault files, never commit without the owner's go.
