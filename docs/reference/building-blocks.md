# Building blocks

Every part of agent-hq, where it lives and what it does at runtime. Back to the [README](../../README.md).

| Block | Lives in | What it does at runtime |
|-------|----------|-------------------------|
| **Lead skills** | `plugins/agent-hq/skills/{build,office}-lead` | Turn your session into the team lead when you type the command |
| **Process + contracts** | `plugins/agent-hq/process/` | The rules the lead and every subagent read first: loop, stop points, blocker definition |
| **Roles** (11 subagents) | `plugins/agent-hq/agents/` | Spawned by the lead as `agent-hq:<role>`, one work package each — see [Roles](roles.md) |
| **Templates** | `plugins/agent-hq/templates/` | Research, design, work package, ledger — copied into each topic |
| **`hq.py`** | `plugins/agent-hq/scripts/` | Status of the topics, the board, resume and Desk made from it, timelog, metrics, ID check, scoped commits, doctor ([CLI](hq-cli.md)) |
| **Gates** | `[[gates]]` in your profile, run by `plugins/agent-hq/scripts/gates.py` | Your checks, run on every change and recorded per commit; a push needs a green record ([Add a gate](../how-to/add-a-gate.md)) |
| **Loop** | `plugins/agent-hq/process/loop.toml`, `scripts/loop.py` | The build loop as a graph: allowed steps, the lead's instruction at each ([How the loop works](../explanation/the-loop.md)) |
| **PR watcher** | `plugins/agent-hq/scripts/pr_watch.py` | Waits in the background and wakes the lead on CI results, conflicts and comments ([Watch pull requests](../how-to/watch-pull-requests.md)) |
| **loop-panel** (optional) | `plugins/loop-panel/` | Live, read-only view of the loop beside the chat ([Use the loop panel](../how-to/use-the-loop-panel.md)) |
| **Guardrail hooks** | `plugins/agent-hq/hooks/` | Block `--no-verify`, merge/ready, broad process kills, pushes without green gates, extra bot rounds, full-file reads by read-only roles ([Hooks](hooks.md)) |
| **Stack skill** | `plugins/stack-*/` or your project's `.claude/skills/` | How to code, test, gate and run one toolchain; named in every brief ([Add a stack](../how-to/add-a-stack.md)) |
| **Profile** | `.agent-hq/profile.toml` in your project | Everything project-specific; the plugins themselves contain no project facts ([Profile](profile.md)) |
| **Learnings** | `.agent-hq/learnings.md` in your project | Project-only rules that `/agent-hq:retro` adds after your approval ([Learnings](../explanation/learnings.md)) |
| **kb-vault** (optional) | `plugins/kb-vault/` | Long-term knowledge base: architecture, ADRs, implementation notes, concepts, meetings, glossary, inbox; grows along the way ([Use kb-vault](../how-to/use-kb-vault.md)) |
| **feature-atlas** (optional, on kb-vault) | `plugins/feature-atlas/` | One card per feature with code evidence, dependencies, invariants and stale tracking; built in a separate, costly generation run ([Build a feature atlas](../how-to/build-a-feature-atlas.md)) |

## The 11 roles at a glance

| Role | Phase | Writes code? | Output |
|------|-------|--------------|--------|
| researcher | Research | no | `research.md`: facts, affected files, risks, open questions |
| expert | Panel, panel review | no | One perspective (UX, architect, test user …) with evidence and a rebuttal |
| test-writer | Tests first | tests only | Failing tests along the acceptance criteria |
| implementer | Implement, fix rounds | yes | Green tests, small Conventional Commits |
| reviewer | Review | no | Blockers vs. follow-ups against design, rules and contracts |
| ui-verifier | Review (visible UI) | no | Measured target/actual table, light and dark, with screenshots |
| pr-shepherd | Handoff, CI rounds | fixes only | Draft PR with review focus; one round per CI or bot event |
| archivist | Done | notes only | Archive summary with metrics, worktrees removed |
| pr-reviewer | Office | no | Verdict and inline comment drafts in your voice |
| issue-writer | Office | no | Issue and epic drafts, never filed without your yes |
| governance-analyst | Office | no | CI, dependency and review-flow analysis with a recommendation |

Details per role (tools, brief, model): [Roles reference](roles.md).
