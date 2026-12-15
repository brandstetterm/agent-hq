# Watch pull requests and set up review bots

After the draft PR the lead watches it, so you never have to report a red CI or a new comment. This guide explains what
wakes the lead and how to mute bots that comment without a finding. Back to the [README](../../README.md).

## What happens by default

The lead starts `pr_watch.py` in the background. It asks GitHub through your `gh` login: every minute while
checks run, otherwise every 5 minutes. It only reads and costs no tokens while nothing happens. It ends on an event, and
its end wakes the lead:

| Event | Notes |
|-------|-------|
| CI red | All failed checks together, once the rest has finished, after 15 minutes at the latest |
| CI green | Once per commit |
| Merge conflict | Once until it is resolved |
| Comment or review by someone else | Also when one is edited. Your own account does not count |
| Merged, closed | The lead closes the topic |

The lead does one round: the `pr-shepherd` sorts the findings; if something has to change, the topic goes back to
Implement and through gates and review again. Then the watcher starts again.

It runs as long as your Claude Code session, at most 72 hours at a time. In a new session
`/agent-hq:build-lead continue` starts it again. Nothing to set up, except `github = "owner/repo"` in the `[[repos]]` entry.

## Review bots

Without a review bot, leave this out. With one, every comment wakes the lead, also "0 findings". Mute those:

```toml
[[review_bots]]
name = "Acme Review"
login = "acme-review"
ignore = "\\b0 findings\\b"
```

- `name`: how the bot appears in the lead's messages.
- `login`: the GitHub account, with or without `[bot]`. Leave it out if several bots share one account
  (`github-actions`); then `ignore` applies to all comments, so make the pattern specific, e.g. a hidden marker the bot
  writes (`<!-- acme-summary -->.*\\b0 findings`).
- `ignore`: a [regular expression](https://docs.python.org/3/library/re.html) searched in the comment; `.` also matches
  line breaks. Backslashes are doubled in TOML strings. `".*"` with a `login` mutes a bot completely.

How many rounds the team does for bot findings is `[review] max_rounds`; after that the rest goes to you.

## Check it

One poll in the terminal, without waiting:

```bash
python3 <path to agent-hq>/plugins/agent-hq/scripts/pr_watch.py B-014 --pr web#512 --once
```

It prints the events the lead would get. They count as reported afterwards, so use this only for a PR nobody watches.

## Related

- [gates.py, loop.py, pr_watch.py](../reference/loop-cli.md) · [Profile reference](../reference/profile.md)
- [Use the loop panel](use-the-loop-panel.md): shows CI, conflicts, comments and whether the PR is watched
