# Add your own gate

A **gate** is a check every change must pass before the team pushes it: types, lint, tests, or anything of your own.
This guide adds one, with a mutation-test threshold as the example. Back to the [README](../../README.md).

Gates are entries in `.agent-hq/profile.toml`. `gates.py` runs them on the changed files and writes a record for the
commit; the guard hook refuses `git push` while the last commit has no green record. So a gate is enforced, not just
asked for in a prompt.

## The short way

```text
/agent-hq:add-gate Stryker mutation tests in web, changed code at least 90 %
```

Claude looks up how the check runs in your repo, writes the entry (and a script, if one command is not enough), tries it
on a real change and starts it in **report** mode: you see the result on every change, and nothing is blocked yet.

Without text, `/agent-hq:add-gate` proposes gates for the tools your repos already use (TypeScript, ESLint, Biome,
Prettier, Vitest, Jest, ruff, Black, flake8, mypy, pytest, Go, Cargo). `/agent-hq:init` does the same for a new project.

## By hand: one command

```toml
[[gates]]
name = "types"
run = "pnpm exec tsc --noEmit"

[[gates]]
name = "eslint"
files = ["**/*.{ts,tsx}"]
run = "pnpm exec eslint {changed}"
```

- Exit code 0 means passed, anything else red.
- `files` limits the gate to matching changes. With no matching file the gate passes without running.
- `{changed}` becomes the matching changed files. Other placeholders: `{base}` (merge base), `{wt}` (worktree),
  `{project}` (the folder that contains `.agent-hq/`). They are quoted for the shell already.
- The command runs in the repo's folder of the worktree (`path` of the `[[repos]]` entry). In a project with several
  repos add `repo = "web"`, or the gate runs in each of them.

All keys: [Profile → `[[gates]]`](../reference/profile.md#gates-one-block-per-check).

## By hand: a check with a threshold

Put the logic into a script in your project and call it. Example, mutation tests with
[StrykerJS](https://stryker-mutator.io): they change the code on purpose and count how often a test notices.

1. Copy the template from the `stack-typescript` plugin to `.agent-hq/gates/mutation.py`
   ([source](../../plugins/stack-typescript/templates/gates/mutation.py)). It mutates only the changed lines and runs only
   the tests of those files, which is far quicker than the whole repo. A very small change has too few mutants for a fair
   percentage: below 20, up to 2 may survive whatever `--min` says (`--few`, `--max-missed`).
2. Add the entry:

   ```toml
   [[gates]]
   name = "mutation"
   repo = "web"
   files = ["src/**/*.{ts,tsx}", "!**/*.{test,spec}.{ts,tsx}"]
   when = "handoff"          # once, before the first push
   mode = "report"           # show it, do not block yet
   on_fail = "test-writer"   # who gets the output when it is red
   run = "python3 {project}/.agent-hq/gates/mutation.py --base {base} --min 90 {changed}"
   ```

Writing your own script: print what to fix on red, keep it short, and end with a line `::gate <short result>`:

```text
::gate 87 % (27/31)
```

That text appears next to the gate in the output and in the [loop panel](use-the-loop-panel.md).

## Try it

Run one gate on a worktree without writing a record (`G` = `<path to agent-hq>/plugins/agent-hq/scripts/gates.py`):

```console
$ python3 $G run --only mutation --wt .worktrees/B-014-wp01
! mutation 87 % (27/31) (19.7 s) — only reports, does not block: do not fix it because of this
src/export/csv.ts:14 ConditionalExpression: if (!rows.length) return ''  →  false
…
```

`python3 $G list` shows the gates of a checkout, `hq.py doctor` checks all entries.

## From report to block

Start a threshold in `report` mode. Every result is kept in `.agent-hq/.state/gate-results.jsonl`, and
`/agent-hq:retro` uses it to propose a decision: does the gate find real gaps, or mostly noise? Then change one word:

```toml
mode = "block"
```

## When a gate is red

The lead gives the output to `on_fail` (default: the implementer), who fixes and commits; then the gates run again. You
see none of that unless the rounds run out.

| Situation | What happens |
|-----------|--------------|
| A new commit after a green run | The record no longer counts; the gates run again |
| You add or change a blocking gate | It must have run before the next push |
| You push by hand from a feature branch | The same rule applies in every Claude Code session of the project. Your own terminal is not affected |
| You want to push anyway | Tell Claude; it sets `AGENT_HQ_ALLOW_UNGATED_PUSH=1` for that one command |
| You want it softer for a while | `[loop] enforce = "warn"` (a notice instead of a block) or `"off"` |

## Related

- [Profile reference](../reference/profile.md) · [gates.py, loop.py, pr_watch.py](../reference/loop-cli.md) ·
  [Hooks](../reference/hooks.md)
- [How the loop works](../explanation/the-loop.md)
