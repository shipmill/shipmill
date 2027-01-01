### Fixed

- Merge gate: a pull request a session pushed a commit to owes the independent review whoever opened it, so a Dependabot or person's pull request a session changed reads UNREVIEWED until another session's review record or a trusted person's approval covers its head, and `state watch` and `items show` read it so too, so status doesn't list it to merge; the plan and outside-files checks still hold only an agent's (#3956)
