# Add a role

How to add a project-specific subagent (for example a security auditor, a migration checker or a copy editor) that
the leads spawn next to the eleven built-in roles. Back to the [README](../../README.md).

The built-in roles live in the plugin and are the same in every project. A role that only this project needs goes into
the project's own `.claude/agents/` folder. Nothing in the plugin changes.

## 1. Decide: read-only or writing

| Kind | Examples | Tools | Writes |
|------|----------|-------|--------|
| Read-only, reports in the handoff | auditor, checker, second reviewer | `disallowedTools: Edit, Write, NotebookEdit` | nothing; the lead records findings in `ledger.md` |
| Read-only, writes one note | analyst, researcher variant | `disallowedTools: Edit, NotebookEdit` | exactly one result file in the topic folder, named in the brief |
| Writing | data-migration author, docs writer | default tools | only the owned files of its work package, in its worktree; commits there |

Prefer read-only. A writing role gets its own work package with disjoint owned files, like `implementer`. Judging
stays independent: a role that writes code never reviews it.

## 2. Create the agent file

`.claude/agents/security-auditor.md` in the project root:

```markdown
---
name: security-auditor
description: Read-only security review of one agent-hq work package diff — authentication and authorization paths,
  input validation, secrets, data exposure across users. Use in the build team after the gates are green, for work
  packages that touch auth, payments or personal data.
model: opus
disallowedTools: Edit, Write, NotebookEdit
---

You are **security-auditor** in the build team. First read the agent-hq member contract at the path your brief gives
(`…/process/contracts/member.md`), then your brief. The member contract applies in full: work only on the brief's goal,
write nothing outside it, never merge, never post, handoff of at most 15 lines.

## Scope
Round 1: `git -C <worktree> diff <base>...HEAD`. Later rounds: only the fix commits named in the brief.

## Blockers (only these)
- Missing or bypassable authorization check on a new or changed path (give the request that gets through).
- Untrusted input reaching a query, a shell, a file path or HTML without validation or escaping.
- Secrets in code, logs or test fixtures.
- Data of one user visible to another.
Everything else is a follow-up.

## Output (handoff)
Verdict: approve | changes-required
Blockers: [S1] path:line — problem — scenario — minimal fix
Follow-ups: path:line — note
```

**Frontmatter**

| Key | Required | Notes |
|-----|----------|-------|
| `name` | yes | Lowercase with hyphens. This is the `subagent_type` the lead uses and the agent type the guard hook sees. Do not reuse a built-in role name. |
| `description` | yes | When to use it, in one or two sentences. The lead and Claude Code match on it. |
| `model` | no | `opus`, `sonnet`, `haiku` or a full model id. Profile `[models]` can override it per role. |
| `tools` / `disallowedTools` | no | Allow list or deny list. Read-only roles deny `Edit` and `NotebookEdit`, and `Write` if they write nothing. |
| `effort`, `color`, `maxTurns`, `skills` | no | As in the built-in agents. |

**Body:** start with the member contract and the brief, like every built-in role. In plugin files the contract is
referenced as `${CLAUDE_PLUGIN_ROOT}/process/contracts/member.md`, but Claude Code fills in that variable only in
plugin files, not in your project's agents. So the agent reads the contract at the path the brief gives, and the lead
puts the full path into the brief (it knows the plugin path from its own instructions; see step 3). Then state the
role's scope, its blocker definition (if it reviews) and the exact output format.

If the role works in a repo, add "Load the stack skill named in your brief and follow its sections …" so it gets the
same toolchain knowledge as the built-in roles.

## 3. Tell the lead about it

The leads load `.agent-hq/learnings.md` at every start and pass relevant rules into briefs. Add one rule there, under
the team that uses the role:

```markdown
## Build
- Work packages that touch authentication, payments or personal data get a security review in parallel with
  `agent-hq:reviewer`: spawn `subagent_type: "security-auditor"`. Its brief names the worktree, the base, the fix
  commits in later rounds and the full path of the agent-hq member contract. Its blockers go into `ledger.md` like
  reviewer blockers; log them with `--stage reviewer`.
```

State **when** to use it, **what goes into its brief**, and **where its result goes**. Timelog stages are a fixed set
(`gates`, `reviewer`, `panel`, `ui-verifier`, `bot`, `owner`, `post-merge`), so pick the closest one.

For a planned topic you can also name the role directly: in the design's work-package table (`Agent` column) or in a
work-package file (`- **Agent:** security-auditor`).

If you want a different model for it in this project only, add it to the profile:

```toml
[models]
security-auditor = "sonnet"
```

## 4. Put read-only roles under the read brake

The core guard stops read-only subagents from reading whole large files (see [Hooks](../reference/hooks.md)). It
applies only to agent types listed in the profile. Add your role:

```toml
[guardrails]
read_only_roles = ["researcher", "reviewer", "expert", "pr-reviewer", "governance-analyst", "Explore",
                   "security-auditor"]
```

The list replaces the default, so keep the built-in names. A project agent's type is its bare `name`; plugin agents
appear as `plugin:role`, and both forms match. Writing roles stay off the list.

## 5. Try it

1. Start a new Claude session in the project (agents are loaded at session start).
2. `/agent-hq:build-lead <a task that touches auth>` and check in the design that a work package or review step names
   `security-auditor`.
3. After its run, its findings should show up in `ledger.md` and as a `--stage reviewer` line in the topic timelog.

If the lead skips it, make the learnings rule more concrete (name the paths or the kind of change that triggers it).

## When it should be a built-in role instead

If the role would help any team, not only this project, propose it for the plugin: run `/agent-hq:retro`, tag the
proposal `core`, and follow [Contributing](../../CONTRIBUTING.md). See [Where learnings go](../explanation/learnings.md).
