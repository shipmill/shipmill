### Fixed

- A gate tick whose change check saw new work but whose launch stopped before a session started (`HOOKS_FAILED`, `PYPI_WAIT`, a Claude Code or GitHub auth failure, or a launch withdrawn or lost to another holder's claims) keeps that change pending in `precheck.json`, so the next tick runs the change check once `--every` is due and the ticks between read `change seen at <time>; the change check runs at <time>`, instead of staying QUIET with `no change since <old cursor>; pre-check unchanged` for up to 60 minutes (#2200)
