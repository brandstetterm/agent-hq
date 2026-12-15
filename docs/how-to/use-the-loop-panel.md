# Use the loop panel

A live view of the build loop beside the chat: where a topic stands, which gates are green, what the PR is doing. It is
an optional plugin and read-only; you steer through the chat. Back to the [README](../../README.md).

![The loop panel: the build loop as a graph, the current step highlighted, gate results and PR state on their steps](../img/loop-panel.png)

## Install and open

```bash
claude plugin install loop-panel@agent-hq --scope project
```

It needs `agent-hq` 0.4 or newer and a Claude Code version that supports mods (plugins with their own panels). Restart
Claude Code, then type:

```text
/loop-panel
```

The panel shows the topic of your session and refreshes every 5 seconds while it is open.

## Read it

| You see | Meaning |
|---------|---------|
| Yellow step `»◆ Gates«` | The topic is here now; yellow lines are the possible ways on |
| Green step `✓` | The topic has been here |
| Grey step | Not reached yet |
| `Gates ×3`, `fail ×2` | How often the step was entered, and how often this way back was taken. The sum stands above the graph (`2 loops: …`) |
| `✓ types` `✗ tests` `◌ eslint` `· build` | Gate green, red, running, waiting. `!` is red but only reports; `↻` is outdated by a newer commit |
| `CI 2 red`, `conflict`, `7 comments`, `not watched` | State of the PR at its last check. `not watched`: start the watcher by telling the lead to continue |

Click a step for its instruction, its next steps and, on gates and PR, the details: durations, error output, links.

- **Machines**: the graph of each flow. Picking a flow stops following your session's topic; `/loop-panel` follows again.
- **Work**: all topics in the loop with their last steps. Click one to see it in the graph.
- **Node types**: the legend.
- **Steps** shows the graph as a list, **Export graph** copies it as [Mermaid](https://mermaid.js.org).

## When something is missing

| Symptom | Fix |
|---------|-----|
| "agent-hq 0.4 or newer is not installed for this project" | `claude plugin update agent-hq@agent-hq --scope project`, then restart |
| "No topics in the loop" | Only topics started with `/agent-hq:build-lead` since 0.4 appear |
| A topic stays at an old step | The panel shows what the lead recorded. Ask it to continue the topic |
| A gate step shows no results | No `[[gates]]` apply to this repo ([Add a gate](add-a-gate.md)) |
