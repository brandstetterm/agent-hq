# Changelog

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
