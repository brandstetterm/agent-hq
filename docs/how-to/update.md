# Update

How to move a project to a newer version of the agent-hq plugins, what an update changes and what it never touches.
Back to the [README](../../README.md).

## Update

1. Fetch the latest catalog of the marketplace:

   ```bash
   claude plugin marketplace update agent-hq
   ```

2. Update each plugin the project uses, with the scope you installed it with:

   ```bash
   claude plugin update agent-hq@agent-hq --scope project
   claude plugin update loop-panel@agent-hq --scope project           # if installed
   claude plugin update stack-typescript@agent-hq --scope project     # the packs you use
   claude plugin update kb-vault@agent-hq --scope project             # if installed
   claude plugin update feature-atlas@agent-hq --scope project        # if installed
   ```

3. Restart Claude Code. Plugins are loaded at session start; a running session keeps the old version.

4. Check the setup in the project:

   ```text
   /agent-hq:init --check
   ```

5. Read the [CHANGELOG](../../CHANGELOG.md) entries since your last version. Some releases add profile keys or
   template files; the changelog says whether you need to do anything.

A running topic is safe to continue after an update: its state is in the work root, and the new lead picks it up with
`/agent-hq:build-lead continue`.

## 0.4 → 0.5 (one status file per topic)

Each topic now has a `status.md`; `board.md`, `resume.md` and `Desk.md` are generated from them. Until you migrate, `hq.py`
stops with a message and changes nothing.

1. **End running lead sessions** of the project. An old session would go on writing `board.md` by hand.
2. Update the plugins (above), then look at what would happen:

   ```bash
   python3 <path to agent-hq>/plugins/agent-hq/scripts/hq.py migrate --dry-run
   ```

   Or start `/agent-hq:build-lead continue`: the lead shows you the same and asks.
3. Run it without `--dry-run`. Lines starting with `!` are contradictions in the old board, e.g. one ID in two columns.
4. **Go through `resume-old.md` once** with the lead: open questions and next steps into the topics, what remains of
   finished topics as `- [ ]` lines under `## Follow-ups` in their archive notes. The script cannot split free text safely.

Nothing is deleted: the old files stay as `board-old.md` and `resume-old.md` until you remove them, the team `timelog.md`
stays where it is. The next `hq.py commit` takes the three generated files out of git.
The `README.md` in your work root still describes the old files; replace it with the
[new one](../../plugins/agent-hq/templates/work/README.md) if you did not change it.

Also changed:

- **The column follows the loop step.** Rules in `learnings.md` that ask for `hq.py board …` after a step can go.
- **Own skills or scripts** that call `board`, `next-id`, `resume`, `summary` or `desk` work until 0.7.0
  ([replacements](../reference/hq-cli.md#older-commands)).
- **`stack = "nextjs-pnpm"` or `"python-uv"`** no longer resolves, as announced: write `"nextjs"` or `"python"`.

## 0.3 → 0.4 (enforced gates, the loop, PR watcher, panel)

Your profile keeps working, and nothing blocks a push until you add `[[gates]]`. After updating:

1. **Turn gates on** (recommended): `/agent-hq:add-gate` proposes entries for the tools your repos use. From the first entry
   on, a branch of that repo is pushed only when its gates are green, in every Claude Code session of the project.
2. **You use `[review] extra_gates`:** it still works, run by hand and not enforced. Move each command into a `[[gates]]`
   entry (`name` and `run` are enough) and delete the key; `doctor` warns until then.
3. **You have a review bot:** add it as [`[[review_bots]]`](watch-pull-requests.md#review-bots), so it wakes the lead only
   with findings.
4. **Optional:** the live panel, `claude plugin install loop-panel@agent-hq --scope project`
   ([Use the loop panel](use-the-loop-panel.md)).

New without any setup: the lead moves topics through a [state machine](../explanation/the-loop.md), and a Stop hook
holds a turn once that ends in the middle of a step without a reason. Too strict? `[loop] enforce = "warn"` or `"off"`.
Running topics enter the loop when you continue them. The new folder `.agent-hq/.state/` ignores itself in git.

## 0.3 → 0.3.1 / kb-vault 0.1 → 0.2 (feature atlas split off)

kb-vault 0.2 is the knowledge base only; the feature atlas moved into its own plugin, `feature-atlas` (on kb-vault).
The core and the stack packs change only in wording.

- **You use the atlas** (cards, `atlas.py` lookups, stale tracking): after updating, also install the new plugin and
  run `/feature-atlas:feature-atlas-init` (see [Build a feature atlas](build-a-feature-atlas.md)):

  ```bash
  claude plugin install feature-atlas@agent-hq --scope project
  ```

  Your existing cards and `[kb] atlas_dir` stay as they are; feature-atlas reads them.
- **You use only the knowledge base**, or neither: nothing to do.

## Migrate from 0.2 to 0.3 (layered stack packs)

0.3 replaces the packs `stack-nextjs-pnpm` and `stack-python-uv` with layered packs: `stack-typescript` (base),
`stack-react` (on typescript), `stack-nextjs` (on react + typescript) and `stack-python` (pip, Poetry or uv).

1. Update the core as above, then swap the packs:

   ```bash
   claude plugin uninstall stack-nextjs-pnpm@agent-hq --scope project
   claude plugin install stack-typescript@agent-hq --scope project
   claude plugin install stack-react@agent-hq --scope project
   claude plugin install stack-nextjs@agent-hq --scope project

   claude plugin uninstall stack-python-uv@agent-hq --scope project
   claude plugin install stack-python@agent-hq --scope project
   ```

   Install only the layers your repos use (a React app without Next.js: `stack-typescript` + `stack-react`).

2. The profile keeps working: `stack = "nextjs-pnpm"` resolves to `typescript, react, nextjs` and `stack = "python-uv"`
   to `python`. `hq.py doctor` warns (`!`) about each legacy name; change the line to `stack = "nextjs"` or
   `stack = "python"`. Since 0.5.0 the old names no longer resolve.

3. Scripts that read `hq.py profile --json`: `repos[].stack_skills` is the new list (base first);
   `repos[].stack_skill` now holds only the top layer.

4. Restart Claude Code and run `/agent-hq:init --check`.

## Versions

- Each plugin has its own version in `plugins/<name>/.claude-plugin/plugin.json`, following semantic versioning. All
  plugins started at `0.1.0`.
- `CHANGELOG.md` in the repo root lists the changes per plugin and release.
- `claude plugin list` shows what is installed.
- Stack packs and `kb-vault` declare a dependency on `agent-hq`; `feature-atlas` depends on `kb-vault`. Update the core together with the packs.

## What an update changes, and what it never touches

| Changes | Never touched |
|---------|---------------|
| The installed plugin copy (skills, agents, process, templates, `hq.py`, hooks). It is a read-only cache that is replaced as a whole. | `.agent-hq/profile.toml` |
| | `.agent-hq/learnings.md` |
| | The work root (boards, topics, archive, `Desk.md`, `me/tasks.md`) |
| | `.claude/settings.json`, `CLAUDE.md`, your project agents and skills (`.claude/agents/`, `.claude/skills/`) |
| | The vault |

That is why project rules must never be written into the plugin: an update would delete them. `/agent-hq:retro`
writes project rules to `learnings.md` and generic proposals to a file in your work root.

**New template files** (for example a new note in the work-root skeleton or the vault) are not copied into existing
projects automatically. Pick them up with the setup commands, which only add missing files and never overwrite:

- `/agent-hq:init` — adds missing work-root files, missing `ask` permissions and the `CLAUDE.md` block if absent.
  `/agent-hq:init --refresh` only adds `[[repos]]` blocks for newly detected repos.
- `/kb-vault:kb-vault-init` — adds missing vault template files.
- `/feature-atlas:feature-atlas-init` — adds missing atlas files (see [Build a feature atlas](build-a-feature-atlas.md)).

**New profile keys** have defaults, so an old profile keeps working. Add a key only when you want a value other than the
default (see [Profile reference](../reference/profile.md)).

## Update from a local clone (plugin development)

When you work on the plugins themselves, point a project at your clone instead of the published repo.

**Option 1 — local marketplace.** Add the clone as a marketplace and install from it:

```bash
claude plugin marketplace add /path/to/agent-hq
claude plugin install agent-hq@agent-hq --scope project
```

The marketplace is named `agent-hq` either way. Remove the remote one first
(`claude plugin marketplace remove agent-hq`) if both would be configured. After changing files in the clone, run
`claude plugin marketplace update agent-hq`, then `claude plugin update agent-hq@agent-hq --scope project`, and restart.
If the update reports nothing to do, bump `version` in the plugin's `plugin.json`: installed copies are kept per
version.

**Option 2 — load for one session.** Start Claude with the plugin folder directly; nothing is installed:

```bash
claude --plugin-dir /path/to/agent-hq/plugins/agent-hq --plugin-dir /path/to/agent-hq/plugins/stack-python
```

Edits in the clone take effect at the next session start. Uninstall or disable the marketplace copy of the same plugin
for that project first, so the two do not both load. For `hq.py doctor` to see plugins loaded this way, set
`AGENT_HQ_PLUGIN_DIRS=/path/to/agent-hq/plugins`.

More in [Contributing](../../CONTRIBUTING.md).
