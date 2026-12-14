<!-- agent-hq:start -->
## Agent teams (agent-hq)

The owner works as product owner; a lead session orchestrates subagents. Start with `/agent-hq:build-lead <task|continue>`
(features, bugs, PR maintenance) or `/agent-hq:office-lead <review PR #N|issue: …|governance: …|continue>`;
`/agent-hq:retro` for process improvement, `/agent-hq:init` to (re)run the setup.
- Profile: `.agent-hq/profile.toml` (repos, stacks, work root, IDs, external effects). Project rules: `.agent-hq/learnings.md`.
- All working state (boards, topics, decision logs, inbox, archive, `Desk.md`, `me/tasks.md`) lives in the work root
  named in the profile, maintained via the plugin's `hq.py`.
- Nothing with external effect (comments, issues, reviews, pushes to others' branches) without the owner's explicit yes.
<!-- agent-hq:end -->
