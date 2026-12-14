---
name: kb-vault-init
description: Set up the kb-vault knowledge base for this project — adds a [kb] section to .agent-hq/profile.toml if it is missing (asks the owner for the vault folder) and scaffolds the vault zones, templates, Feature Atlas entry note and .gitignore without overwriting anything. Idempotent; safe to run again after a plugin update to add new template files. Use when the owner types /kb-vault:kb-vault-init or asks to set up or repair the knowledge base vault.
---

# kb-vault init

Script: `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/atlas.py` (below `atlas.py`), run from the project folder.

1. **Profile.** Read `.agent-hq/profile.toml` (walk up from the current folder). Missing: stop and tell the owner to
   run the agent-hq init skill first.
2. **[kb] present** (with `root`): keep it, go to step 4. A `[kb]` table without `root` cannot be fixed by the
   script: show the owner the line to add and stop.
3. **[kb] missing:** ask one question card (AskUserQuestion; in the profile's `chat_language`; recommended option
   first, marked "(recommended)"):
   - "Where should the knowledge base vault live?" Options: the folder that contains `[work].root` when the work
     root is a subfolder (e.g. work root `notes/work` -> `notes`) (recommended); a new folder `kb`; an existing
     Obsidian vault (owner gives the path); "Other".
   - Only if the owner wants a different atlas folder: `atlas_dir` (default `Product/Feature Atlas`).
   Without an answer in this turn: stop with `USER INPUT REQUIRED: kb-vault vault folder`.
4. **Preview:** `atlas.py init --vault-root <answer> [--atlas-dir <dir>] --dry-run` (flags are ignored when [kb]
   exists). Check that the target is the intended folder.
5. **Apply:** `atlas.py init --vault-root <answer> [--atlas-dir <dir>]`. It appends `[kb]` to the profile only when
   missing, copies `templates/vault/**` into the vault root skipping every existing file, maps the template atlas
   folder to `atlas_dir`, and merges missing lines into an existing `.gitignore`.
6. **Report** to the owner in two to five lines: vault path, files created vs. kept, whether the vault is in a git
   repository (if not: offer `git init` in the vault, do not run it unasked), and whether `[work].root` lies inside
   the vault (if not, `find --work` cannot see the working state; that is fine).
7. **Atlas baseline (optional, only if the owner wants a Feature Atlas now):** cards are built by agents per
   `${CLAUDE_PLUGIN_ROOT}/CARD_SPEC.md`; see "Building an atlas from scratch" in the `kb-vault:kb-vault` skill's
   `references/atlas.md`. Do not start that job from init.

Never overwrite or delete vault files, never touch the working state, never commit without the owner's go.
