# Changelog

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
