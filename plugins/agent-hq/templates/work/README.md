# Work root — rules

Working state of the agent teams (agent-hq). The owner reads this folder and the chat; the leads write it.

- **One place for working state.** Topics (status, research, design with decision log, ledger, panel,
  work packages, timelog), office drafts, inbox and archive live here and nowhere else.
- **Where a topic stands** is in its `status.md` and nowhere else. `hq.py set` changes it; correcting the file by hand
  is fine too, then run `hq.py views`.
- **Generated, not hand-edited:** `Desk.md`, `board.md` and `resume.md` are rewritten from the status files on every
  change and are not in git. Missing after a fresh clone? `hq.py views`.
- **Writes:** the lead writes everything; members write only the result files their brief names, inside their topic.
  Only the lead commits (`hq.py commit`, only touched paths — parallel sessions share this folder).
- **Never here:** secrets, tokens, personal data, real user content.
- **Binary files** (screenshots, PDFs, exports, logs) are gitignored and stay local.
- Work IDs (topic, WP and decision numbers) belong here only — never in product code, commits or PR text.
- Links are plain Markdown links.

| Path | Content |
|------|---------|
| `Desk.md` | generated: what waits on the owner (questions, reviews) |
| `me/tasks.md` | the owner's inbox for new tasks |
| `<team>/board.md` | generated: columns Backlog → Research → Decision → Design → Ready → In Progress → Review → Done |
| `<team>/resume.md` | generated: open topics with question and next step, open follow-ups |
| `<team>/inbox/` | incoming work for the team (one file per item) |
| `<team>/topics/<ID>-<slug>/` | active topics; `status.md` says where each one stands |
| `<team>/archive/` | finished topics: result, balance, metrics, open follow-ups; retro protocols |
