### Fixed

- Merge gate: `**/` in a Protected areas glob of `REVIEW.md` now matches no folder too, as git reads it, at the
  glob's start and inside it. `**/*.sql` covers `schema.sql` at the repository's root, and `src/**/auth.py` covers
  `src/auth.py`; before, a change to such a file passed without the question. Everything a glob matched it still
  matches. A pull request that changes such a file now asks the maintainer. A glob of `[decisions.paths]` matches
  the same way, so its level now holds for the root's files too: check a `**/` glob there that sets a level below
  its zone's (#3829)
