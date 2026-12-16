# Changelog

## 0.6.0 — unreleased
agent-hq no longer depends on one harness or one model provider: the same team runs in Claude Code, OpenCode and Codex.
- agent-hq: **`hq.py harness install opencode codex`** writes skills, roles and hooks in the format of each harness. Models
  per harness in the profile (`[harness.opencode] strong = "…"`). Notes and loop state are shared, so a topic can start in
  one harness and go on in another. How: [Use OpenCode or Codex](docs/how-to/use-another-harness.md).
- agent-hq: **the push gate as git hook**, `gates.py hook`: git itself refuses a branch without green gates, in every
  harness and for people. Hooks a project already has stay as they are.
- agent-hq: skills and contracts say what to do; `process/harness.md` says how each harness does it.
- Not available outside Claude Code: the PR watcher in the background and `loop-panel`.

## 0.5.0 — 2026-12-16
One status file per topic. Parallel sessions no longer overwrite each other's board. **Needs a step after updating:**
`hq.py migrate`, see [Update](docs/how-to/update.md#04--05-one-status-file-per-topic).
- agent-hq: each topic's state is in `topics/<ID>-<slug>/status.md` (column, loop step, open question, next step, PRs).
  `board.md`, `resume.md` and `Desk.md` are generated from it and no longer in git.
- agent-hq: new `hq.py new` (reserves the ID, safe in parallel), `set`, `list`, `close`, `views`, `migrate`. `board`,
  `next-id`, `resume`, `summary` and `desk` work on the status files until 0.7.0.
- agent-hq: **the board column follows the loop step** (`column` per step in `loop.toml`); leaving a step of the owner
  clears the open question. `loop.py resume` continues from `status.md` on another computer.
- agent-hq: what remains of a finished topic is a checklist in its archive note and shows in `resume.md` until checked.
- agent-hq: the team `timelog.md` is gone. Result, duration and agent time are in the archive note, `hq.py list --done`
  shows them across topics. An existing file stays and is still read.
- agent-hq: `hq.py commit` waits when another session holds git's lock; `hq.py set` warns when another session changed the
  topic in the last 30 minutes; `doctor` checks status files and double IDs.
- agent-hq, `stack-typescript` 0.5.0: the stack names `nextjs-pnpm` and `python-uv` no longer resolve, as announced.

## 0.4.0 — 2026-12-15
The build loop becomes a state machine, and gates are enforced instead of requested.
- agent-hq: **own gates** as `[[gates]]` in the profile. `gates.py` runs them on the changed files and records the result
  for the commit; guard rule (f) refuses `git push` and `gh pr create` without a green record. `mode = "report"` for
  gates on trial, `when = "handoff"` for slow ones. New skill **`/agent-hq:add-gate`**; `/agent-hq:init` proposes gates for the
  tools it finds. Without `[[gates]]` nothing is enforced.
- agent-hq: **`loop.py`** and `process/loop.toml`: allowed steps, the lead's instruction at each, four flows
  (`feature`, `bugfix`, `fast`, `pr-maintenance`); projects change them in `.agent-hq/loop.toml`. A Stop hook holds a turn
  once that ends in the middle of a step without a stop line. `[loop] enforce = "block" | "warn" | "off"`.
- agent-hq: **`pr_watch.py`** watches draft PRs in the background and wakes the lead on CI results, conflicts, comments and
  merges; `[[review_bots]]` mutes bot comments without a finding.
- Marketplace: new optional plugin **`loop-panel` 0.1.0**: `/loop-panel` shows the loop as a live graph with gate results,
  PR state and how often a topic went back.
- `stack-typescript` 0.4.0: template for a mutation-test gate (StrykerJS, changed lines only). `stack-python` 0.3.2: wording.
- `hq.py doctor` checks gates and the loop graph; `hq.py profile` lists them. `[review] extra_gates` is legacy (still run by
  hand, `doctor` warns). The stack aliases `nextjs-pnpm` and `python-uv` stay until 0.5.0.
- Fix: in a project whose repo is the project root, `hq.py` called from a team worktree used the worktree's own profile copy
  and wrote notes there. It now always uses the profile beside the main checkout.
- Docs: how-tos for gates, PR watching, the loop and the panel, an explanation of the loop, a reference for the three
  scripts; `scripts/ci_check_docs.py` keeps keys, version and links in step. What to do when updating:
  [Update](docs/how-to/update.md#03--04-enforced-gates-the-loop-pr-watcher-panel).

## 0.3.1 — 2026-12-14
Project memory in three tiers: the logbook (core), the knowledge base (`kb-vault`) and the feature atlas, now its own
plugin with a generator.
- Marketplace: new plugin **`feature-atlas` 0.1.0** (depends on `kb-vault`): one card per feature with
  `repo:path:line` evidence, dependencies and invariants. `atlas.py` (`find` over cards, `owner`, `deps`, `stale`,
  `marked`, `mark-stale`, `index`, `init`), `CARD_SPEC.md`, skills `feature-atlas` (lookups, upkeep) and
  `feature-atlas-init`. New skill **`atlas-build [area]`**: areas proposed by an agent and decided by the owner
  (`atlas-areas.toml`), a deterministic inventory at pinned commits (`inventory.py plan|cost|status|findings|baseline|clean`),
  a cost card before anything starts, readers per reading part (≤ 4 in parallel, `READER_SPEC.md`), one author and one
  verifier per area, findings with claims checked/wrong. One area per run by default; resumable. Uses `graphify`
  for a code graph when it is installed.
- **`kb-vault` 0.2.0** is the knowledge base only: zones, templates, `kb-vault-init`, skill `kb-vault`, new
  `vault.py find|init`. The atlas parts moved to `feature-atlas`; atlas users install it and run
  `/feature-atlas:feature-atlas-init` (cards and `[kb] atlas_dir` stay as they are).
- agent-hq: process, lead skills and roles tell the two apart — notes, ADRs and concepts through `kb-vault`; cards,
  `owner`/`deps`, invariants and stale state through `feature-atlas`; `mark-stale` after a merge only with
  feature-atlas. `init` names both optional tiers.
- Stack packs: optional section "Entry points" (where behaviour starts) for researchers and atlas readers.
- Docs: README "Your project's memory" (three tiers, why a feature atlas), hero, new how-to
  [Build a feature atlas](docs/how-to/build-a-feature-atlas.md).

## 0.3.0 — 2026-12-14
Layered stack packs: a repo may have several stacks, and the built-in packs split into a base and layers.
- Marketplace: new packs `stack-typescript` (base for any TypeScript repo), `stack-react` (React UI layer, any
  bundler; needs typescript), `stack-nextjs` (Next.js layer; needs react + typescript) and `stack-python` (pip, Poetry
  or uv). They replace `stack-nextjs-pnpm` and `stack-python-uv`, which are removed.
- agent-hq: `repos[].stack` accepts a name or a list (`stack = ["typescript", "my-layer"]`); `repos[].stack_skill`
  likewise (explicit skill names, override). Built-ins: `typescript`, `react`, `nextjs`, `python`. Layering:
  `nextjs` implies react + typescript, `react` implies typescript; `profile.py` expands, dedupes and orders the skills
  base → top. `other` cannot be combined with other stacks.
- agent-hq: legacy stack names keep working for one minor version: `nextjs-pnpm` → `nextjs` (typescript, react,
  nextjs), `python-uv` → `python`. `hq.py doctor` warns (!) with the replacement; the aliases go in 0.4.0.
- agent-hq: `hq.py profile` shows all resolved skills per repo (`skills a, b, c`, base first). `--json` adds
  `repos[].stack_skills` (list) and `repos[].stacks` (expanded names); `repos[].stack_skill` is now the top layer
  only, kept for 0.2 callers. `hq.py doctor` checks every resolved skill, one line each.
- agent-hq: process, contracts, lead skills, agents and the WP template say "the stack skills named in your brief":
  members load all, base first, and a higher layer wins where they differ. The stack-pack template has a
  "Builds on:" line for layer packs.
- agent-hq: `/agent-hq:init` detects `typescript` (`typescript` dependency or `tsconfig.json`), `react` and `nextjs`
  (writes the top layer only) with any package manager, offers `typescript` for JS-only repos, and maps
  `pyproject.toml` / `requirements.txt` / `setup.py` to `python`. `/agent-hq:new-stack` can draft a layer on a
  built-in base.

## 0.2.2 — 2026-12-14
Fixes from an end-to-end run: notes repos, panel levels, a permission gap for `gh api`, and CI for this repo.
- agent-hq: `/agent-hq:init` with `work.git = true` makes the notes either their own repo or tracked in the product
  repo, never ignored and uncommitted. For an own repo it excludes the work root from the product repo, runs
  `git init -b main` in the work root and commits the skeleton; for tracked notes it makes sure the work root is not
  git-ignored. The work-root git question now also appears when the work root lies inside a product repo.
- agent-hq: `hq.py doctor` checks the work root's git when `work.git = true`: ✗ if it is in no git work tree or is
  ignored by the repo it is in (`git check-ignore`), with the fix (`git init` the work root, or un-ignore it).
- agent-hq: expert-panel levels follow the risk: none for a small, clearly specified change without a design decision
  (and every `fast:` task); small (2 roles) for a real design decision with limited blast radius; full (3–4 roles)
  when a user-facing flow, architecture, security/permissions, data model/migrations or public contracts are
  affected. The lead writes level and one-line reason into `design.md` before spawning. The panel review before the
  push runs only after a panel: one role (the most relevant to the diff) at small, the same roles at full.
- agent-hq: guard rule (e): a `gh api` call that writes (`-X`/`--method` POST, PUT, PATCH, DELETE in any position
  and form such as `-XPOST` or `--method=POST`, or `-f`/`-F`/`--field`/`--raw-field`/`--input` without an explicit
  GET) returns an "ask" decision naming the endpoint. The `Bash(gh api -X POST *)` permission prompt matched only one
  word order. New optional profile key `[external_effects] api_allow` (path prefixes that may write without asking).
- Repo: GitHub Actions CI (unit tests on Python 3.9 and 3.12, JSON manifests, `scripts/ci_check_refs.py` checks that
  every `${CLAUDE_PLUGIN_ROOT}/…` path in the plugins exists); CI badge in the README.

## 0.2.1 — 2026-12-14
Monorepos: repo entries may be subproject folders inside one git checkout.
- agent-hq: `repos[].path` may point to a folder inside a git checkout; several entries may share one checkout and
  `github`. `profile.py` resolves each entry's checkout (`git rev-parse --show-toplevel`); `hq.py profile` shows
  `subproject <subdir> of <checkout>`, `--json` adds `repos[].git_root` and `git_subdir`.
- agent-hq: `hq.py doctor` accepts a path inside a git work tree (✓ "subproject of …") and checks the base branch in
  that checkout; only a path outside every git repo is ✗. The worktree-dir warning names `.git/info/exclude` (local)
  and `.gitignore` (shared).
- agent-hq: process, lead contract, build-lead, archivist, WP template and the stack-pack template: worktrees are per
  git checkout (created from `git_root`), a WP works and runs its gates in `<worktree>/<git_subdir>`; a change across
  subprojects of one checkout is one branch and one PR.
- agent-hq: `/agent-hq:init` scans workspace members (`pnpm-workspace.yaml`, `package.json` `"workspaces"`, else
  `apps/*`, `packages/*`, `services/*`, `libs/*`) and proposes one repo entry per subproject (root only with its own
  stack; root lockfiles count for members); project name defaults to the `origin` repository name, else the main
  checkout's folder (not a linked worktree's); offers to ignore the worktree dir via `.git/info/exclude`
  (recommended) or `.gitignore`.
- stack-nextjs-pnpm, stack-python-uv: section Worktree creates and removes worktrees from the checkout root and
  installs in the work dir `<wt>` (subproject folder in a monorepo).
- kb-vault: rename tracking (`git diff --relative`) works for subproject repos.
- stack-nextjs-pnpm, stack-python-uv, kb-vault: version 0.1.1.

## 0.2.0 — 2026-12-14
Open stacks: agent-hq works with any toolchain, not only the two built-in packs.
- agent-hq: `repos[].stack` accepts any kebab-case name; new optional `repos[].stack_skill`. Resolution in
  `profile.py`: `stack_skill` → built-in pack (`nextjs-pnpm`, `python-uv`) → none for `other` → project-local
  `stack-<name>` in `.claude/skills/`. `hq.py profile` (and `--json`) shows the resolved skill per repo.
- agent-hq: `hq.py doctor` checks profile, work root, repos (path, git, base branch), stack skills (project-local,
  installed plugins, `AGENT_HQ_PLUGIN_DIRS`), `gh` auth, git user and the ignored worktree dir (✓ / ! / ✗, exit 1 on ✗).
- agent-hq: new skill `/agent-hq:new-stack <name> [repo-key]` drafts a project-local stack skill from the repo's
  manifests, CI and docs; template `templates/stack-pack/` (SKILL.md with the seven sections + plugin.json for
  promoting it into a marketplace pack).
- agent-hq: `/agent-hq:init` detects more stacks (go, rust, jvm-maven/gradle, flutter, node-npm/yarn/pnpm,
  python-pip), offers new-stack for stacks without a skill, ends with the doctor; `--check` runs only the doctor.
- agent-hq: agents, process, build-lead and the WP template name "the stack skill in your brief" instead of
  listing the two built-in packs.

## 0.1.0 — 2026-12-14 (internal)
First extraction of a project-specific agent-team setup into generic plugins.
- agent-hq: build/office leads, retro, init; 11 roles (backend/frontend implementer and test-writer merged into
  one role each, stack knowledge moved to skills); English process and contracts; `hq.py` with structured log
  tags, `next-id`, `commit` (path-scoped), `idcheck`, `profile`; guardrail hooks (no --no-verify, no merge/ready,
  no broad process kills, read brake for read-only roles, bot-round cap).
- stack-nextjs-pnpm, stack-python-uv: stack skills with identical section headings; scoped-test guard for pnpm.
- kb-vault: vault zones, feature atlas (find, owner, deps, stale, mark-stale, index, init).
- Config moved from per-user plugin settings to a per-project `.agent-hq/profile.toml`.
