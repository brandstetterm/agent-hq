---
type: index
status: active
---

# Feature Atlas - Findings

Things verifiers noticed in the code that a person should look at (inconsistencies, dead paths, security-relevant
observations), and how many claims they checked and found wrong. The build writes one section per area between
`atlas-build` markers (`inventory.py findings <area>` rewrites it); keep hand-written notes outside the markers.
One bullet per finding: card link, finding, evidence `repo:path:line`. When a finding becomes an issue, add the issue
link to its bullet.
