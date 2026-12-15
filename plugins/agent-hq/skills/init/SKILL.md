---
name: init
description: Interactive setup of agent-hq for the current project — detects repos and stacks, asks the owner a few questions, writes .agent-hq/profile.toml and learnings.md, scaffolds the work root, merges permission prompts for external effects into .claude/settings.json, appends the CLAUDE.md block and checks the needed stack skills (offers /agent-hq:new-stack for stacks without one) and ends with hq.py doctor; --check only runs the doctor. Safe to re-run (never overwrites). Use when the owner types /agent-hq:init, sets up agent-hq in a new project, or a lead skill reports a missing profile.
argument-hint: "[--refresh | --check]"
---

# agent-hq init

Set up this project for the agent teams. The project root is the folder Claude was started in (`$PWD`). Never write
into `${CLAUDE_PLUGIN_ROOT}`. **Re-run safety:** never overwrite an existing file; merge or skip and report what
already existed. `--refresh` = re-detect repos and add missing `[[repos]]` blocks to an existing profile, nothing else.
`--check` = only run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/hq.py doctor`, report its ✗ and ! lines with their fixes in
the chat (≤ 10 lines) and stop; write nothing.

## 1. Inspect (read only)
- Existing setup: `.agent-hq/profile.toml`, `.agent-hq/learnings.md`, `.claude/settings.json`, `CLAUDE.md`. If a
  profile exists, read it; ask only for values it lacks.
- Python: `python3 --version` must be ≥ 3.9 (the scripts bundle their own TOML reader). If not, tell the owner and continue.
- Checkouts: the project root itself if it is a git repo, plus git checkouts below it:
  `find . -maxdepth 3 -name .git -not -path "*/node_modules/*" -not -path "./<worktree dir>/*"` (skip linked worktrees
  whose `.git` is a file pointing into another repo's `worktrees/`). Per checkout:
  - base: `git -C <path> symbolic-ref --short refs/remotes/origin/HEAD` minus `origin/`; fallback
    `git -C <path> branch --show-current`
  - github: `owner/name` parsed from `git -C <path> remote get-url origin` (empty if not GitHub)
- Subprojects (monorepos): per checkout, besides its root, scan workspace members for manifests (skip
  `node_modules`, `.venv`, the worktree dir):
  - members declared by `pnpm-workspace.yaml` (`packages:` globs) or the `"workspaces"` globs of the root
    `package.json` (array, or `{ "packages": [...] }`);
  - otherwise the folders `apps/*`, `packages/*`, `services/*`, `libs/*` (depth ≤ 2 below the checkout root).
  A member folder with its own manifest (`package.json`, `pyproject.toml`, `go.mod`, `Cargo.toml`, `pom.xml`,
  `build.gradle(.kts)`, `pubspec.yaml`) is a subproject. Lockfiles count from the member folder or, if it has none, from
  the checkout root (a pnpm workspace has one root `pnpm-lock.yaml`).
- Repo entries: one per subproject (key = its folder name, path = the subfolder, base and github of its checkout;
  several entries share one checkout). The checkout root gets its own entry only if it has a code stack of its own
  (not just a workspace `package.json` without app code and dependencies like `next`); a checkout without
  subprojects is one entry as before. Per entry:
  - stack (first match, manifests in the entry folder; any package manager or lockfile):
    - `package.json` with a `typescript` dependency (any dependency section) or a `tsconfig.json` → `typescript`; with
      a `react` dependency as well → `react`; with a `next` dependency as well → `nextjs`. Write only the top layer
      (e.g. `stack = "nextjs"`): it implies its bases (nextjs → react + typescript, react → typescript).
    - `package.json` without TypeScript → mark it "JS only" in the repo table and fold a choice into question 3's
      text: `typescript` anyway (the pack's gates and tooling mostly apply; its type-check gate does not) or a
      project-local stack via `/agent-hq:new-stack` (e.g. `node-npm`). Default: `typescript` with that note.
    - `pyproject.toml`, `requirements.txt` or `setup.py` → `python` (uv, Poetry or plain pip alike).
    - `go.mod` → `go`; `Cargo.toml` → `rust`; `pom.xml` → `jvm-maven`; `build.gradle` / `build.gradle.kts` →
      `jvm-gradle`; `pubspec.yaml` → `flutter`; else `other`.
  - rules: those of `CLAUDE.md`, `AGENTS.md`, `.claude/rules/*.md` that exist in the entry folder or, for a
    subproject, in its checkout root (paths relative to the entry folder, e.g. `../../CLAUDE.md`); docs: `README.md`
    if present
  - key: short lowercase alias from the folder name (unique; on a clash prefix the parent, e.g. `apps-web`)
- Owner default: `git config user.name`. Project name default: the repository name from
  `git remote get-url origin` (last path segment without `.git`); without a remote, the folder name of the main
  checkout — the parent of `git rev-parse --path-format=absolute --git-common-dir` — so a linked worktree does not
  leak its own folder name; outside git, the project root's folder name.
- Worktree dir: if the project root is a git repo and `git check-ignore -q <worktree.dir>/x` fails, it is not ignored
  (question 5 below).
- Show the detected repos as a short table in the chat (key, path, checkout, base, stack).

## 2. One question card
`AskUserQuestion` (no tool → the same as a numbered list in the chat), recommendation first, only missing values:
1. **Owner name** — options: the git user name (recommended), "Other" for free text.
2. **Chat language** — options: `en` (recommended unless the owner writes in another language), the language the owner
   uses in this chat, "Other".
3. **Work root** — options: `notes/work` (recommended), `.agent-hq/work`, "Other" (path relative to the project root).
   Warn in the description if a choice lies inside a product repo (notes would land in product commits).
4. **Version the work root with git?** Notes either live in their own repo (excluded from the product repo) or are
   tracked in the product repo, never ignored and uncommitted. If the chosen work root is not inside a git repo:
   "Yes, git init (recommended)" / "No" (→ `work.git = false`). If it lies inside a product repo: "Own git repo in
   the work root, excluded from the product repo (recommended)" / "Tracked in the product repo (notes go into product
   commits)" / "No git" (→ `work.git = false`). Skip the question if the work root already is the top of its own repo.
5. Only if the worktree dir is not git-ignored: **Ignore `<worktree.dir>/`?** — "In `.git/info/exclude` (local to
   this clone, nothing to commit; recommended)" / "In `.gitignore` (shared with the team)" / "No". If all five
   questions apply, ask this one in a second card (a card holds at most four).
Also ask for corrections to the repo table only if detection was ambiguous (fold into question 3's text otherwise).

## 3. Write project files (skip any that exist)
1. `.agent-hq/profile.toml` from `${CLAUDE_PLUGIN_ROOT}/templates/profile.toml`: fill `project.name` (default from §1),
   `owner`, `chat_language`, `work.root`, `work.git`, `github.org` (most common org of the repos, else remove the line),
   leave `project.context` as a placeholder for the owner. Replace the commented `[[repos]]` example with one block per
   detected repo. Set `ui_check.design_source = "figma"` only if the owner mentions a Figma source. With `--refresh` or
   an existing profile: append only `[[repos]]` blocks whose `path` is missing.
   Then the gates: `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/gates.py detect` proposes `[[gates]]` blocks from each repo's
   tools and prints none that exist. Append its blocks to the profile below `[review]` and list them (name, command) in the
   summary: from then on a branch is pushed only when they are green. An existing profile gets them only after the owner's
   yes (one more question; with `--refresh` only name the command). Do not invent gates `detect` did not find; for more
   there is `/agent-hq:add-gate`.
2. `.agent-hq/learnings.md` from `${CLAUDE_PLUGIN_ROOT}/templates/learnings.md`.
3. Work root: `mkdir -p <work_root> && cp -Rn "${CLAUDE_PLUGIN_ROOT}/templates/work/." "<work_root>/"` (`-n` keeps
   existing files), then `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/hq.py views` (writes `Desk.md`, `board.md`, `resume.md`; it
   refuses in a work root from before 0.5: show the owner `hq.py migrate --dry-run` and run `hq.py migrate` after their yes).
   Then, with `work.git = true`, per the owner's answer to question 4:
   - **Own repo** (also the default when the work root is in no git repo): unless
     `git -C <work_root> rev-parse --show-toplevel` already prints the work root itself, first append
     `<work_root relative to the product checkout>/` once to that checkout's
     `git rev-parse --path-format=absolute --git-path info/exclude` (only if the work root lies inside a product
     repo), then `git -C <work_root> init -b main`, `git -C <work_root> add -A` and
     `git -C <work_root> commit -m "chore: scaffold agent-hq work root"`.
   - **Tracked in the product repo:** the work root must not be ignored there. If
     `git -C <work_root> check-ignore -q .agent-hq-probe` succeeds, remove the matching entry (`git check-ignore -v`
     names file and line) after telling the owner, or ask; never leave it ignored with `work.git = true`. No commit
     here: the first `hq.py commit` records the skeleton.
   With `work.git = false` nothing is initialized. The doctor (§5) reports ✗ when `work.git = true` but the work root
   is in no git repo or is ignored by the repo it is in.
4. Permissions: merge `Bash(<cmd> *)` for every entry of `[external_effects].ask` into `permissions.ask` of
   `.claude/settings.json` (create file/keys as needed, keep every other key and entry, no duplicates):
   ```bash
   python3 - .claude/settings.json "<cmd 1>" "<cmd 2>" <<'PY'
   import json, os, sys
   p = sys.argv[1]; os.makedirs(os.path.dirname(p), exist_ok=True)
   d = json.load(open(p)) if os.path.exists(p) else {}
   ask = d.setdefault("permissions", {}).setdefault("ask", [])
   added = [r for r in (f"Bash({c} *)" for c in sys.argv[2:]) if r not in ask]
   ask.extend(added)
   open(p, "w").write(json.dumps(d, indent=2) + "\n"); print("added:", added)
   PY
   ```
5. `CLAUDE.md` at the project root: if it does not contain `<!-- agent-hq:start -->`, append
   `${CLAUDE_PLUGIN_ROOT}/templates/claude-md-snippet.md` (create the file if missing).
6. Worktree dir (only with the owner's choice from question 5): append `<worktree.dir>/` once to the file
   `git rev-parse --path-format=absolute --git-path info/exclude` names (`.git/info/exclude`; also correct in a
   linked worktree) or to `.gitignore` at the project root. "No" → leave it; the doctor keeps warning.

## 4. Verify
Run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/hq.py profile` (bundled TOML reader, works without `tomllib`). An error means
the profile is broken: fix it before the summary. It prints the resolved stack skills per repo (base first). Then
`python3 ${CLAUDE_PLUGIN_ROOT}/scripts/hq.py views` to confirm the work root is usable.

## 5. Check stack skills
A repo's stack skills resolve as: `stack_skill` (one or a list) if set → per stack name, layers expanded base first,
the built-in pack (`typescript`, `react`, `nextjs`, `python`) or the project-local `stack-<stack>` in
`.claude/skills/` → none for `other`. Then:
- Built-in pack not installed → give the commands for every layer, e.g. for `nextjs`:
  `claude plugin install stack-typescript@agent-hq --scope project` (same for `stack-react`, `stack-nextjs`).
- Detected stack without a resolvable skill (e.g. `go`, `node-npm`) → offer `/agent-hq:new-stack <stack> <repo-key>`
  per stack (one line each); do not run it unasked. Until it exists the doctor reports ✗ for that repo.
- Stack `other` → WPs there get no stack skill; the lead takes gates and worktree commands from
  `.agent-hq/learnings.md`.
Mention once the optional live panel (`loop-panel@agent-hq`, command `/loop-panel`) and the two optional tiers: knowledge base `kb-vault@agent-hq` (grows along the way) and feature atlas
`feature-atlas@agent-hq` (a separate, costlier generation run; see the feature-atlas how-to). Finally run
`python3 ${CLAUDE_PLUGIN_ROOT}/scripts/hq.py doctor` and keep its ✗ / ! lines for the summary.

## 6. Summary (chat, ≤ 15 lines)
Files created / skipped (already existed) / merged, repos with key, base, stack and stack skills, doctor ✗ / ! lines
with fixes (missing plugins with install commands, `/agent-hq:new-stack` offers), the gates now active and how to change
them (`[[gates]]`, `/agent-hq:add-gate`), open items for the owner (fill `project.context`, review `[external_effects]`, worktree dir still not ignored). End with
how to start: `/agent-hq:build-lead <task>` or `/agent-hq:office-lead <task>`.
