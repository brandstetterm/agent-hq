# Areas file (`atlas-areas.toml`)

Lives in the atlas folder (`<vault>/<atlas_dir>/atlas-areas.toml`), is committed with the vault, and is the owner's
decision about how the product splits into areas. `inventory.py plan` reads it; every non-test source file goes to the
**first** area whose globs match it, in file order.

```toml
version = 1

[inventory]                          # optional
cap = 16000                          # max lines per reading part (also: inventory.py plan --cap)
extra_extensions = [".yaml"]         # add to the built-in source extensions
# extensions = [".py", ".sql"]       # or replace them entirely
exclude = ["**/migrations/**"]       # more globs to skip, on top of tests, vendored, generated and hidden files
include_tests = false                # tests are skipped unless this is true

[[areas]]
slug = "billing"                     # lowercase, digits, dashes; part ids and folders in the build folder use it
title = "Billing and Invoices"       # folder name of the area in the atlas and the cards' `area`
paths = { web = ["src/billing/", "src/**/*Invoice*"], api = ["app/billing/**"] }

[[areas]]
slug = "accounts"
title = "Accounts and Sign-in"
paths = { web = ["src/accounts/**"], api = ["app/auth/**", "app/users/**"] }

[[areas]]                            # catch-all last: what no feature area claims
slug = "platform"
title = "Platform and Shared Code"
paths = { "*" = ["**"] }
```

## Globs

- Relative to the repo key's `path` from the profile (the same paths cards use in `code_paths`).
- `**` spans folders, `*` and `?` stay inside one folder. A trailing `/`, or a pattern without wildcards, matches the
  folder and everything below it.
- `paths` maps profile repo keys to glob lists; the key `"*"` applies to every repo.
- Case-sensitive. Order matters: put narrow areas before broad ones and a catch-all last.

## A good split

- 5 to 25 areas for a typical product; an area becomes 6 to 20 cards (`CARD_SPEC.md`).
- Split by what users and operators see (billing, search, admin), plus one or two platform areas (auth, jobs,
  shared UI). Folder structure and entry points (routes, endpoints, CLI commands, workers) are the evidence.
- One area may span several repos: front end and back end of a feature belong together.
- Keep areas under about 100,000 lines where you can; larger ones work but need more reading parts and a busier author.
- `inventory.py plan` lists unassigned files by folder and patterns that matched nothing. Aim for no unassigned files,
  or a deliberate catch-all area.
