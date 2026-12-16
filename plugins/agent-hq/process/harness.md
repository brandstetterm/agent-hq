# Harness notes

agent-hq runs in Claude Code, OpenCode and Codex. Skills, roles and contracts say **what** to do; this table says how your
harness does it. Find your column once at the start of a session.

| The text says | Claude Code | OpenCode | Codex |
|---|---|---|---|
| **skill** `agent-hq:build-lead` | `/agent-hq:build-lead …` | skill `agent-hq-build-lead` | `$agent-hq-build-lead …` |
| **question card** | `AskUserQuestion` | `question` tool | numbered questions in the chat |
| **start role** `agent-hq:<role>` | Agent tool, `subagent_type: "agent-hq:<role>"` | `task` tool, `subagent_type: "agent-hq-<role>"` | `spawn_agent`, `agent_type: "agent-hq-<role>"`, then wait for it |
| **project role** `<role>` | `.claude/agents/<role>.md` | `.opencode/agents/<role>.md` | `.codex/agents/<role>.toml` |
| **in the background** (PR watcher) | Bash `run_in_background`, its end wakes you | not available, see below | not available, see below |
| **session transcripts** | `~/.claude/projects/<encoded project path>/*.jsonl` | `opencode session list`, `opencode export <id>` | `$CODEX_HOME/sessions/` (`~/.codex/sessions/`) |

`${CLAUDE_PLUGIN_ROOT}` in any file you read is the agent-hq plugin folder: the parent of the folder this file is in.
In OpenCode and Codex every name with a colon is written with a hyphen: `stack-python:python` → `stack-python-python`.

## Without background commands

Do not start `pr_watch.py` and do not poll. After the draft PR, end the turn with `REVIEW READY: <ID>` and say that nobody
watches the PR until the next session turn. At every turn start check CI, conflicts and comments of your open PRs once
(`gh pr view <N> --json state,mergeable,statusCheckRollup,comments`) and do the round that is due.

## Guards

- The push gate, the command guard and the stop rule are the same scripts everywhere. The git hook of `gates.py hook` holds
  the push gate even where a harness hook does not run.
- Where a harness cannot show a permission question for a writing `gh api` call, the guard refuses it. Ask the owner in the
  chat, then repeat the call with `AGENT_HQ_ALLOW_API_WRITE=1`. Never set it without their yes.
- Codex runs project hooks only after the owner trusted them once with `/hooks`; until then nothing is guarded there but git.
- The sandbox of Codex may keep `.git` read-only. If a commit fails for that reason, ask for the permission the harness
  offers; never turn the sandbox off yourself.
