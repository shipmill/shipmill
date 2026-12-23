### Fixed

- An organization member whose membership is private is no longer an outsider to the gate: where GitHub's author association reads NONE or CONTRIBUTOR to the token that asks, the repo's permission read decides, and write, maintain or admin access trusts the author (D-223, refining D-16), read once per author per run and failing closed, so the gate, `items show` and the scripts give one answer whichever token reads; `doctor` names a person whose permission the App's token can't read, with the workaround (#3299)
