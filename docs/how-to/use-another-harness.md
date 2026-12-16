# Use OpenCode or Codex

How to run the agent-hq teams in [OpenCode](https://opencode.ai) or [Codex](https://github.com/openai/codex), instead of or
beside Claude Code. Back to the [README](../../README.md).

Your notes, the state of the loop and the gates do not belong to a harness. A topic can start in one and go on in another.

## Set it up

1. Clone agent-hq; the generated files point into the clone:

   ```bash
   git clone https://github.com/brandstetterm/agent-hq ~/agent-hq
   ```

2. The project needs `.agent-hq/profile.toml`. Without Claude Code copy
   [the template](../../plugins/agent-hq/templates/profile.toml), fill in the values in angle brackets and create the work root
   from [`templates/work`](../../plugins/agent-hq/templates/work/README.md).
3. Say which models the roles use ([keys](../reference/profile.md#harnessopencode-harnesscodex)):

   ```toml
   [harness.opencode]
   strong = "provider/large-model"
   standard = "provider/medium-model"
   light = "provider/small-model"
   ```

4. In the project:

   ```bash
   python3 ~/agent-hq/plugins/agent-hq/scripts/hq.py harness install opencode codex
   python3 ~/agent-hq/plugins/agent-hq/scripts/gates.py hook --wt <checkout>    # per repository with [[gates]]
   ```

5. Restart the harness. **Codex:** trust the project and then its hooks with `/hooks`. Until you do, Codex skips them without
   a word and only the git hook protects a push.

## Start the team

| | Type |
|---|---|
| OpenCode | `Use the skill agent-hq-build-lead: <task>` |
| Codex | `$agent-hq-build-lead <task>` |

To switch in the middle of a topic, let the lead stop (it commits its notes), then start the other harness with `continue`.

## What differs

| | Claude Code | OpenCode | Codex |
|---|---|---|---|
| Skills, roles, notes, loop, gates | yes | yes | yes |
| Push gate, command guard, stop rule | yes | yes | yes, after `/hooks` |
| Question cards | yes | yes | questions in the chat |
| PR watcher wakes the lead | yes | no, the lead checks at every turn start | no, same |
| `loop-panel` | yes | no | no |

The prompts of agent-hq were written and tuned with Claude models. Expect other models to behave differently: try a `fast:`
task first, and keep a strong model for the reviewer.

## After an update of agent-hq

`git pull` in the clone, then `hq.py harness install` in each project. `hq.py doctor` says when the files are out of date.

## Check that the guards hold

```bash
AGENT_HQ_LIVE=1 python3 -m unittest discover -s ~/agent-hq/plugins/agent-hq/scripts -p test_harness_live.py
```

Runs your installed OpenCode and Codex against a fake model on your machine: no account, no cost. Tested with OpenCode 1.4.3
and Codex 0.178.0.
