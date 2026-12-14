# Work root — rules

Working state of the agent teams (agent-hq). The owner reads this folder and the chat; the leads write it.

- **One place for working state.** Boards, resume, topics (research, design with decision log, ledger, panel,
  work packages, timelog), office drafts, inbox and archive live here and nowhere else.
- **Generated, not hand-edited:** `Desk.md` and the board/timelog lines are maintained by `hq.py`
  (`board`, `log`, `summary`, `resume`, `desk`, `metrics`).
- **Writes:** the lead writes everything; members write only the result files their brief names, inside their topic.
  Only the lead commits (`hq.py commit`, only touched paths — parallel sessions share this folder).
- **Never here:** secrets, tokens, personal data, real user content.
- **Binary files** (screenshots, PDFs, exports, logs) are gitignored and stay local.
- Work IDs (topic, WP and decision numbers) belong here only — never in product code, commits or PR text.
- Links are plain Markdown links.

| Path | Content |
|------|---------|
| `Desk.md` | what waits on the owner (decisions, reviews) |
| `me/tasks.md` | the owner's inbox for new tasks |
| `<team>/board.md` | columns Backlog → Research → Decision → Design → Ready → In Progress → Review → Done |
| `<team>/resume.md` | ≤ 30 lines, start point for fresh sessions |
| `<team>/timelog.md` | one balance row per finished topic |
| `<team>/inbox/` | incoming work for the team (one file per item) |
| `<team>/topics/<ID>-<slug>/` | active topics |
| `<team>/archive/` | summaries of finished topics with metrics, retro protocols |
