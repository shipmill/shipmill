### Changed

- An issue no longer waits on a `Depends on #N` line or counts a pull request by its `Part of #N` line or a closing keyword's text: the triage, upstream and `status --item` reads take GitHub's blocked-by and sub-issue relations, its closing references, shipmill's own `Part of` line, and the `depends=` and `part_of=` a session records from a person's line with `shipmill readings record`; `specs.py split` and filed plan items write no `Depends on` line, their dependencies being blocked-by relations alone (#2960)
