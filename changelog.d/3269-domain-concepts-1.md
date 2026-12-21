### Changed

- v2's core, build 3 (spec 166): the item, its facts and changes, kind, label, holder, state, step, link, the walk, the read path and the verdicts are `domain/` modules, with `triage_states`, the start predicate's `Clause`, the `app_of` login rule and the `text-wait` label's name; `domain` declares the `Hub` base and `RepoReads`; the old modules import each name back, and no command's output changes (#3269)
