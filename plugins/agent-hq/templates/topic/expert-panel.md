# Expert panel — <ID> <slug>

Level: <small (2 roles) | full (3–4 roles)> · Reason (same line as in `design.md`): <1 sentence>

<!-- small: a real design decision with limited blast radius. full: a user-facing flow, architecture,
security/permissions, data model/migrations or public contracts are affected. No design decision → no panel. -->

## Roles and evidence (lead fills in — every role gets its **own** evidence)
| Role | Angle | Evidence |
|------|-------|----------|
| Senior UI/UX designer | Fidelity to the design source, interaction, states, accessibility (WCAG 2.2 AA); lens: keep it simple · less is more · boring UX is good UX · make it easy · trust usage data over guesses · you are not the user | design nodes, current screenshots, design tokens, usage data |
| Senior developer | Root cause, edge cases, testability, effort | affected files, tests, repro |
| Architect | Cut, dependencies, reuse, cross-repo contracts, flag removal | code map, imports, schemas |
| Test user | User view without code knowledge | running app (port/mode), issue text |
| <more as needed, e.g. security, performance, backend dev> | | |

## Phase 1 — Analysis (one file per role in `panel/<role>.md`, parallel, independent)
1. Problem in my own words · 2. Root cause from my angle (with evidence) · 3. Edge cases ·
4. Solution options (2–3) with consequences · 5. Recommendation + biggest risk · 6. Open questions

## Phase 2 — Rebuttal (one round, each role at the end of its own file)
Only disagreement or additions to the other roles, with reasons. Otherwise "no disagreement".

## Result (lead, in `panel/debate.md`)
- **Consensus** → the lead decides, entry in the decision log of `design.md`.
- **Dissent** → one question per point in the decision round with both positions (role + reason); lead's recommendation first.

## Phase 3 — Panel review before the push (whole diff only)
Level small: one role, the one most relevant to the diff. Level full: the same roles. Blockers per the review rules, the rest follow-ups. Max 1 fix round, re-review of the fix diff only.
