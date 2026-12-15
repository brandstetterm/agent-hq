# Contributing to agent-hq

How to work on the plugins in this marketplace: local setup, tests and validation, the binding conventions, how
proposals from a project's retro become pull requests, and how releases are versioned. Back to the [README](README.md).

## Repository layout

```text
.claude-plugin/marketplace.json     the marketplace: one entry per plugin
plugins/agent-hq/                   core: lead skills, init, retro, new-stack, 11 agents, process, templates, hq.py, hooks
plugins/loop-panel/                 optional live panel (a mod: TypeScript hooks module), reads loop.py export
plugins/stack-typescript/           base stack pack + scoped-test guard hook
plugins/stack-react/                React layer pack (on typescript)
plugins/stack-nextjs/               Next.js layer pack (on react + typescript)
plugins/stack-python/               stack pack
plugins/kb-vault/                   optional knowledge base: skills, vault.py, vault templates
plugins/feature-atlas/              optional feature atlas on kb-vault: skills, atlas.py, inventory.py, specs
docs/                               this documentation (Diátaxis: tutorial, how-to, reference, explanation)
CHANGELOG.md                        changes per plugin and release
```

## Conventions (binding)

Read [docs/CONVENTIONS.md](docs/CONVENTIONS.md) before changing any plugin file. The short version:

- Everything in the plugins is **English**. No project names, people, organizations, ticket numbers or internal IDs.
  A rule that came from an incident is written as the general rule, without the incident.
- Plugin files are read-only at runtime. Reference them as `${CLAUDE_PLUGIN_ROOT}/…` in skill and agent bodies and
  hook commands; refer to other plugins only by skill name (`stack-python:python`, `kb-vault:kb-vault`, `feature-atlas:feature-atlas`).
- All project configuration lives in the project's `.agent-hq/profile.toml`; plugin `userConfig` is not used.
- Scripts and hooks: Python ≥ 3.9, standard library only (TOML via `tomllib`, `tomli` or the bundled `_toml.py`).
- Agents: allowed frontmatter is `name, description, model, effort, tools, disallowedTools, skills, color, maxTurns`.
  Every agent body starts by reading the member contract and its brief. Stack knowledge belongs in stack skills, never
  in agent bodies.
- Stack skills have the seven sections in fixed order: Coding conventions, Testing, Gates, Worktree, Dev server,
  Pre-PR review round, Known pitfalls.
- Hooks fail open, deny with the documented JSON, take overrides only from `AGENT_HQ_*` env variables, and have a unit
  test file.
- Changes to `hq.py` commands, profile keys or hook rules update the matching page in `docs/reference/`.

## Development setup

You need Claude Code, `git`, `gh` and Python ≥ 3.9. Clone the repo, then pick one of two ways to try your changes in a
test project (a throwaway folder with one or two small repos works best; the
[tutorial](docs/tutorial/first-feature.md) builds one).

**Local marketplace** — closest to what users get:

```bash
claude plugin marketplace add /path/to/agent-hq
cd /path/to/test-project
claude plugin install agent-hq@agent-hq --scope project
claude plugin install stack-python@agent-hq --scope project
```

After each change: `claude plugin marketplace update agent-hq`, `claude plugin update <plugin>@agent-hq --scope project`,
restart Claude Code. If the update reports nothing to do, bump `version` in the plugin's `plugin.json` for your test
round.

**Plugin folder per session** — fastest loop, nothing installed:

```bash
cd /path/to/test-project
claude --plugin-dir /path/to/agent-hq/plugins/agent-hq --plugin-dir /path/to/agent-hq/plugins/stack-python
```

Changes take effect at the next session start. Set `AGENT_HQ_PLUGIN_DIRS=/path/to/agent-hq/plugins` so that
`hq.py doctor` finds the packs loaded this way. Do not have the same plugin installed from a marketplace for that
project at the same time.

The scripts also run directly from the clone, against any project with a profile:

```bash
cd /path/to/test-project
python3 /path/to/agent-hq/plugins/agent-hq/scripts/hq.py doctor
python3 /path/to/agent-hq/plugins/kb-vault/scripts/vault.py find login
python3 /path/to/agent-hq/plugins/feature-atlas/scripts/atlas.py owner web/src/login.ts
```

## Tests and validation

Run from the repo root. The tests use `unittest` and need no network (`gh` is mocked); `pytest` works too.

```bash
python3 -m unittest discover -s plugins/agent-hq/scripts -p 'test_*.py'
python3 -m unittest discover -s plugins/agent-hq/hooks -p 'test_*.py'
python3 -m unittest discover -s plugins/stack-typescript/hooks -p 'test_*.py'
python3 -m unittest discover -s plugins/kb-vault/scripts -p 'test_*.py'
python3 -m unittest discover -s plugins/feature-atlas/scripts -p 'test_*.py'
```

Validate the manifests, skills and agents:

```bash
claude plugin validate .                          # marketplace.json and every listed plugin
claude plugin validate plugins/agent-hq           # one plugin
```

Before a PR, also:

- run the scripts once on Python 3.9 if you touched TOML handling (the bundled parser is used there);
- for a new guard rule, add test cases for both the deny and the allow side (quoted text, heredocs, other repos);
- grep your diff for project-specific words; CONVENTIONS §1 lists the kind of names that must not appear;
- try a changed skill or agent once in a test project.

## From a retro proposal to a pull request

Projects never edit the installed plugin. When the owner approves a **core** or **stack** change in
`/agent-hq:retro`, the retro writes a proposal file in that project:
`<work_root>/build/inbox/plugin-proposal-<YYYY-MM-DD>.md`. Each proposal has its scope, the target file in the
plugin, the problem with numbers, the exact change, the expected effect and the risk. See
[Where learnings go](docs/explanation/learnings.md).

To turn it into a PR:

1. Branch from `main` in this repo.
2. Apply the change to the named target file. Rewrite it as a general rule: remove project names, repo paths,
   ticket or topic IDs, and anything that only makes sense in the source project.
3. Check that it does not contradict `process/process.md`, the contracts or another role. A rule that changes the
   loop usually touches `process.md`, the lead contract and the lead skill together.
4. Add or update tests if it changes `hq.py`, `profile.py`, `vault.py`, `atlas.py`, `inventory.py` or a hook. Update the reference docs.
5. Add a `CHANGELOG.md` line and bump the plugin version (below).
6. Open the PR with the proposal's problem, numbers and expected effect in the description, without project details.

Once released, the project removes the matching "pending plugin" bullet from its `learnings.md`.

New stack packs follow [Add a stack → Promote it to a marketplace pack](docs/how-to/add-a-stack.md#promote-it-to-a-marketplace-pack).

## Versioning and CHANGELOG

- Each plugin is versioned on its own in `plugins/<name>/.claude-plugin/plugin.json`, with semantic versioning.
  All plugins started at `0.1.0`.
- **Patch** (`0.1.0` → `0.1.1`): wording, fixes that change no behaviour a project relies on.
- **Minor** (`0.1.x` → `0.2.0`): new commands, roles, profile keys with defaults, new hook rules, process changes.
  While the version is `0.x`, a minor release may also change behaviour; say so in the changelog.
- **Major** (`1.0.0` onwards): profile keys removed or renamed, changed `hq.py` output that prompts parse, anything
  that needs a project to act.
- `CHANGELOG.md` has one section per release with a line per plugin and change. Note what a project must do after
  updating (new profile key, re-run `/agent-hq:init`, `/kb-vault:kb-vault-init` or `/feature-atlas:feature-atlas-init` for new template files).
- A pack that needs a newer core says so in its changelog entry; its `plugin.json` keeps `"dependencies": ["agent-hq"]`.
