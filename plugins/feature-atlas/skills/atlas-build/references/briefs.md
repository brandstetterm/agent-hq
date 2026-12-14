# Briefs for the atlas build agents

Fill the `<…>` placeholders. `W` is the build folder (absolute path), `SPEC` is `${CLAUDE_PLUGIN_ROOT}` of the
feature-atlas plugin (absolute path: the lead substitutes it, agents cannot), `ATLAS` the atlas folder (absolute).
Every agent works read-only on the source trees in `W/pinned.json`; spawn them with `subagent_type:
"general-purpose"`. Add the product context line from the profile (`[project] context`), nothing else about the
project.

## Area proposal (one agent, before the first build)

```text
Propose feature areas for a Feature Atlas of this product: <project context>.
Repos (key -> folder): <key -> path, one per line>.
Read <SPEC>/skills/atlas-build/references/areas.md first and follow its format and "A good split".
Look at the folder structure (two or three levels), the entry points (UI routes, HTTP endpoints, CLI commands,
workers, scheduled jobs) and the README files; do not read the code in depth. Size candidate areas with
`git -C <repo folder> ls-files -z <folder> | xargs -0 wc -l | tail -1`.
Write <W>/areas-proposal.toml (valid TOML in the areas format, catch-all last) and <W>/areas-proposal.md: one row per
area with title, what it contains, main folders, approximate lines, and the alternatives you considered (merge or
split candidates). Write nothing else. Return the table and the two most debatable cuts.
```

## Reader (one per reading part)

```text
You are a reader for the Feature Atlas of <project context>.
First read the spec completely and follow it exactly: <SPEC>/READER_SPEC.md
- Build folder W = <W>
- Area: "<area title>" (slug <slug>)
- Part id: <part id> (<files> files, <lines> lines); file list <W>/parts/<part id>.txt
- Notes file: <W>/notes/<slug>/<part id>.md (if it exists, resume as the spec says)
- Code graph: <"<W>/graph/<key>/graphify-out/graph.json per repo key" | "none, use grep">
Other parts of this area are read by other agents at the same time; do not read their files in depth.
Return the result block the spec describes.
```

## Author (one per area, after all its parts are read)

```text
You are the author for one area of the Feature Atlas of <project context>.
Read both specs completely and follow them: <SPEC>/CARD_SPEC.md and <SPEC>/READER_SPEC.md (layout of the build folder).
- Area: "<area title>" (slug <slug>); output folder <ATLAS>/<area title>/
- Reader notes (read all of them completely): <W>/notes/<slug>/*.md
- Pinned commits for the cards' `commits`: <key: short sha, …>; date for `verified`: <YYYY-MM-DD>; `status: draft`
- <Parts without complete notes: … read those files yourself as far as you can and name the gap under Coverage.>
- Existing cards in the output folder (a rerun): update them in place, keep `## Invariants` as it is.
Steps:
1. List every capability from the notes (the `###` headings under `## Capabilities`).
2. Decide the cards (one card per feature across repositories; see "What a feature is").
3. Write each card as its own file, one by one. Open the code for the central claims of every card and fix what the
   notes got wrong. Put invariant candidates (shared vocabularies, contracts) under `## Open questions` as
   "Invariant candidate: …"; the owner confirms invariants, not you.
4. Write the area note `Area - <area title>.md` with feature table, how the pieces fit, dependencies on other areas,
   "Not carded" and Coverage (parts and commits).
5. Completeness check: every capability from step 1 is in a card or under "Not carded" with a reason.
6. Write <W>/areas/<slug>/author.json: {"area": "<slug>", "cards": [{"title", "file", "summary", "maturity"}],
   "area_note": "<path>", "not_carded": ["…"], "problems": ["…"]} (file paths relative to <ATLAS>).
Return the card list (title, one sentence) and any problems.
```

## Verifier (one per area; for more than 12 cards the lead may split into groups of up to 8)

```text
You are a verifier for the Feature Atlas of <project context>. Your job is to find wrong statements in the cards and
correct them. Assume the cards contain errors until you have checked.
Read <SPEC>/CARD_SPEC.md and <SPEC>/READER_SPEC.md (where the pinned source trees are: <W>/pinned.json) first.
- Area: "<area title>" (slug <slug>), group <n> of <total>. Cards to verify, edit them in place:
  <ATLAS>/<area title>/<card>.md, one per line
For every card:
1. Open each row of the Code map: the file exists and the line shows what the row says (fix a drift of a few lines).
2. Check at least 10 factual statements from How it works, Interfaces, Data, Dependencies and Configuration and access
   against the code at the pinned commit (all of them if the card has fewer): endpoints and methods, flag names, role
   checks, tables and fields, order of steps, external services. Prefer what a reader would rely on most.
3. Check the frontmatter: flags, roles, routes, endpoints and code_paths exist in the code.
4. Correct wrong statements in place with the right fact and evidence; mark what you cannot confirm "(unverified)".
   Do not delete correct content, do not shorten the card, do not touch `## Invariants`.
5. Fix format problems against the spec.
6. Write the last section `## Verification`: date, commits, "N statements checked, M wrong", one line per correction.
7. Set `status: verified` if the card is now reliable, else leave `draft` and say why in `## Verification`.
Then write <W>/areas/<slug>/verify-<n>.json: {"area": "<slug>", "date": "<YYYY-MM-DD>", "cards": [{"title", "path"
(relative to <ATLAS>), "claims_checked", "claims_wrong", "claims_fixed", "status"}], "findings": ["[Card](<Area/Card.md>):
what a person should look at — `key:path:line`"]}. Findings are inconsistencies, dead paths and security-relevant
observations in the code, not card corrections. Do not edit cards outside your list or the Findings note.
Return per card: title, checked, wrong, fixed, status; plus remarks that need a human.
```
