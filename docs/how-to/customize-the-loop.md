# Customize the loop

Change step names, instructions or the way through the build loop for one project. Back to the
[README](../../README.md). What the steps mean: [How the loop works](../explanation/the-loop.md).

Create `.agent-hq/loop.toml`. Write only what differs; every key you set replaces the built-in value
([`process/loop.toml`](../../plugins/agent-hq/process/loop.toml) has the built-in graph and explains all keys).

## Rename a step or change its instruction

```toml
[nodes.ci]
label = "CI and Acme Review"
```

## Add a step

A security check between review and handoff:

```toml
[nodes.review]
next = ["security", "panel-review", "implement"]
labels = { security = "pass", panel-review = "pass + panel", implement = "blocker" }

[nodes.panel-review]
next = ["security", "implement"]
labels = { security = "pass", implement = "blocker" }

[nodes.security]
kind = "agent"
label = "Security review"
do = "security-auditor reviews the whole diff (.claude/agents/security-auditor.md)."
next = ["handoff", "implement"]
labels = { handoff = "pass", implement = "blocker" }
```

Add `column = "Review"` to a step to choose its [board column](../explanation/the-loop.md#why-the-board-follows-the-loop);
without it the topic keeps the column it had. `do` is the instruction the lead gets at this step, so name the role and what it should do. How to write the role:
[Add a role](add-a-role.md).

## Change or add a flow

A flow has a start and may skip steps:

```toml
[flows.hotfix]
start = "implement"
skip = ["panel-review"]
```

The lead uses it when you say so ("as a hotfix") or when `.agent-hq/learnings.md` says when to use it.

## Check it

```console
$ python3 <path to agent-hq>/plugins/agent-hq/scripts/loop.py check
graph ok: 16 steps, flows feature, fast, bugfix, pr-maintenance, hotfix
```

`hq.py doctor` checks it too. A graph is refused if it names unknown steps or if code could reach the draft PR **without
passing a gate step**. Topics that are already running follow the changed graph from their next step.

## Make it softer, or turn it off

```toml
# .agent-hq/profile.toml
[loop]
enforce = "warn"
```

| Value | Push without green gates | Leaving a gate step without green gates | Turn ends in the middle of a step |
|-------|--------------------------|------------------------------------------|------------------------------------|
| `block` (default) | refused | refused | held once |
| `warn` | passes, with a notice | passes, with a notice | passes, with a notice |
| `off` | passes | passes | passes |

A check that only one change should skip: see [Add a gate → When a gate is red](add-a-gate.md#when-a-gate-is-red).
