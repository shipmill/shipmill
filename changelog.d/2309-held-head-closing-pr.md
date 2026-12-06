### Fixed

- `shipmill status --item` on a held project head with an open, non-draft pull request that closes it names that pull request and what holds its merge (checks, mergeability, a question, land at propose) in place of the slot, overdue-plan, or held-label hold, from the read `--item` already makes; with only a draft, only a `Part of` pull request, or none open, the hold reads as before, and `queue` and the summary are unchanged (#2309)
