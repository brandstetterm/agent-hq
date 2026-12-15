# How the loop works

Why the build loop is a state machine with hooks behind it, what each step does and where it can stop. Back to the
[README](../../README.md).

## From instruction to mechanism

A process written as a prompt works most of the time. The exceptions hurt: an agent reports green tests it did not run,
a fix goes out without a new check, a turn ends although work was left. agent-hq therefore keeps the judgement with the
agents and moves the order and the checks into code:

| Part | Does | Can an agent skip it? |
|------|------|-----------------------|
| **Graph** (`loop.py`) | Knows the steps, says what to do at each, refuses steps that are not allowed | It can forget to record a step; the hooks below still hold |
| **Gates** (`gates.py`) | Runs your checks itself and records the result for exactly one commit | No: without a green record the push is refused |
| **Push gate** (guard hook) | Reads the record before `git push` and `gh pr create` | Only with an override that needs your okay |
| **Stop hook** | Holds a turn once that ends in the middle of a step without saying why | It can end the turn on the second try |
| **PR watcher** (`pr_watch.py`) | Wakes the lead on CI results, conflicts and comments | It can forget to start it; `loop.py` then reminds it |

The hooks stop mistakes, not bad intent: they read commands, and a command can be written so that a hook does not
recognize it. Protect your main branch on GitHub as before.

## The steps

```mermaid
flowchart TD
  intake[Intake] --> research[Research]
  intake --> design
  research -->|clear| design[Design]
  research -->|panel| panel[Expert panel]
  research -->|questions| decision
  panel --> decision{{Decision round}}
  panel -->|consensus| design
  decision -->|answered| design
  design --> tests[Tests first] --> implement[Implement] --> gates[/Gates/]
  gates -->|fail| implement
  gates -->|pass| review[Review]
  review -->|blocker| implement
  review -->|"pass + panel"| panelreview[Panel review]
  panelreview -->|blocker| implement
  panelreview -->|pass| handoff
  review -->|pass| handoff[/Handoff/]
  handoff -->|fail| implement
  handoff -->|pass| pr{{Draft PR}}
  pr -->|review notes| implement
  pr -->|"CI red / comment"| ci[PR feedback]
  ci -->|finding| implement
  ci -->|nothing to fix| pr
  pr -->|merged| done([Merged]) --> archive[Archive]
```

- **Every change takes the same way.** Whatever causes a fix — a red gate, a reviewer, a bot, you — it goes back to
  Implement and then through gates and review again. There is no short way to the push.
- **Two steps wait for you:** the decision round and the draft PR. The lead may end its turn there.
- **Gates and Handoff** are both checked by `gates.py`. *Gates* runs after every change, with the quick checks. *Handoff*
  runs before the first push and adds the slow ones (`when = "handoff"`).

Four flows use this graph: `feature` (all steps), `bugfix` (no panel), `fast` (no research, panel or decision round) and
`pr-maintenance` (starts at PR feedback). The lead picks one; you can [change them](../how-to/customize-the-loop.md).

## Why the record belongs to a commit

A gate result says something about one state of the code only. The record holds the commit it was made for, so a new
commit makes it worthless, however small. The run also refuses uncommitted changes, and gates that change files.
The commands come from the profile beside your main checkout, not from a copy in the worktree: an agent cannot loosen its
own gates by editing them on its branch.

## Where the state lives

`.agent-hq/.state/` holds the current step per topic, gate results and PR state. It is local to your machine and ignored
by git. Deleting it loses no work: notes, decisions and the status of each topic live in the work root. The status also
names flow and step, so `loop.py resume` goes on from there, on another computer too.

## Why the board follows the loop

Each step names its board column, and `loop.py` sets it. Two records of the same fact drift apart: an agent that has to
report step and column separately forgets one of them. So red CI takes a topic off your Desk until it is your turn again.

| Steps | Column |
|-------|--------|
| Intake, Research, Expert panel | Research |
| Decision round | Decision |
| Design | Design |
| Tests first to Handoff, PR feedback | In Progress |
| Draft PR | Review |
| Merged, Archive | Done |

Backlog and Ready have no step. The lead sets them with `hq.py set`, which holds until the next step.

## Related

- [Add a gate](../how-to/add-a-gate.md) · [Watch pull requests](../how-to/watch-pull-requests.md) ·
  [Customize the loop](../how-to/customize-the-loop.md) · [Use the loop panel](../how-to/use-the-loop-panel.md)
- Reference: [gates.py, loop.py, pr_watch.py](../reference/loop-cli.md) · [Hooks](../reference/hooks.md)
