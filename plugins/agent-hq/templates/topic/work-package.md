# <ID> WP-<NN> — <title>

- **Agent:** agent-hq:<test-writer | implementer | …>
- **Repo:** <repos[].key> · **Stack skill:** <resolved skill of the repo from `hq.py profile`, or none>
- **Worktree:** `<worktree.dir>/<ID>-wp<NN>` · **Branch:** `<feat|fix>/<issue>-<slug>` · **Base:** `<branch>`
- **Work dir:** `<worktree>/<git_subdir>` (subproject of a shared checkout) or the worktree itself; gates run here
- **Owned files:** <list/globs>
- **Rules to read:** <repos[].rules>

## Goal
## Acceptance criteria
- [ ] …
## Facts (from research/design)
## Invariants (verbatim, if known)
## How it is judged
Gates: stack skill section Gates, scoped to <files>. Review against design.md Rev <N> and ledger.md.
## Do not
## Handoff
<added by the member>
