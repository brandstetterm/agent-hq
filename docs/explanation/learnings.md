# Where learnings go

Why agent-hq sorts every process improvement into one of three scopes (core, stack, project), and where each one
ends up. Back to the [README](../../README.md).

![Every correction becomes a rule in the right place: the retro reads metrics and repeated corrections, proposes at most five changes and tags each as core, stack or project](../img/learnings-flow.png)

## The problem it solves

Every team that works with agents collects corrections: "run the env guard tests before pushing", "never touch port
3000", "the reviewer should not flag naming". Said once in the chat, a correction is gone with the session, and you
repeat it next week. Written into the wrong place, it causes new problems: a project detail in the shared plugin
confuses every other project; a general insight kept in one project helps nobody else; anything written into the
installed plugin is lost at the next update.

So a correction should become a written rule, and the rule should go where it applies.

## The retro

`/agent-hq:retro` (about every three milestones, or after a new model release with `model-compare`) reads targeted
evidence:

- metrics from the archive and `hq.py metrics`: blockers per stage, review rounds, agent time, red gates after handoff;
- **late blockers**, those found by the panel, a bot, you, or after the merge, because they show where an earlier
  stage missed something;
- fix and revert PRs on the same files after a merge;
- the corrections you had to repeat (optionally from the session transcripts);
- the ledgers of active topics and the current `learnings.md`.

It proposes at most five changes. Each has a problem with a number, the exact change and target file, the expected
effect, the risk, and a **scope tag**. You answer on a question card. Nothing changes without your approval, and
agreeing that an idea "sounds good" in passing is not an approval.

## Three scopes

| Scope | Applies to | Lands in | Example |
|-------|------------|----------|---------|
| **core** | Any team that uses agents, whatever the stack | A proposal for `plugins/agent-hq` (process, contracts, roles, templates) | "The reviewer re-checks only the fix diff in round two" |
| **stack** | One toolchain | A proposal for the stack pack (`plugins/stack-*`) | "After merging the base, check for two migration heads" |
| **project** | This project only | `.agent-hq/learnings.md` (one bullet) or a profile key | "In `web`, API calls go through `lib/api/client.ts`" |

**Project** rules go straight into `.agent-hq/learnings.md`, stated as the rule itself, without the story or ticket
behind it. The leads read that file at every start and pass the relevant rules into briefs. A setting that is really a
value (a port, a round limit, a model) goes into `.agent-hq/profile.toml` instead.

**Core and stack** changes are never written into the installed plugin: it is a read-only copy that the next update
replaces. The retro writes a proposal file, `<work_root>/build/inbox/plugin-proposal-<YYYY-MM-DD>.md`, with the scope,
the target file in the plugin, the problem with numbers, the exact change, the expected effect and the risk. That file
becomes a pull request to this repo ([Contributing](../../CONTRIBUTING.md)), and every project gets the rule with the
next release.

If you want the rule active before the release ships, the retro also adds it to `learnings.md`, marked
"pending plugin". Remove that bullet once you have updated to the release that contains it.

## Why the tag decides, not the topic

Most corrections come from one concrete incident. The retro states the general rule and asks which scope it really
belongs to. A rule is **core** only if it would help a team with a different stack and different conventions; when in
doubt it stays **project**, where it is cheap to change. The retro also says when a proposal rests on what happened in
a single topic, so you can weigh it.

## Related

- [Why agent-hq works this way](why-agent-hq.md)
- [Customize for a project → `learnings.md`](../how-to/customize-for-a-project.md#add-rules-only-this-project-needs-learningsmd)
- [Add a stack](../how-to/add-a-stack.md)
