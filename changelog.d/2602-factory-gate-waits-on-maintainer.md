### Fixed

- `shipmill factory`'s gate check reads an UNCHANGED walk whose every handed item holds on the maintainer (a waits-on hold, a needs-decision pull request, a merge only the maintainer makes) as it reads a QUIET tick: ok, naming what each one waits on, with no "read that session" fix; the gate's line names them, and its idle line names the session handed the item last, not first (#2602)
