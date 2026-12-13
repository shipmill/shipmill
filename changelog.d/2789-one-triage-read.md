### Changed

- `shipmill status --item` (its text form), `status --summary`, and `queue` run triage_state.py once: they take the open issues from the read `watch_state.py` makes anyway, which it writes to the file `--triage-out` names, instead of running triage_state.py again with the same flags; on shipmill/shipmill one `status --item` made 60 gh calls, 37 of them GraphQL, where it made 82 and 52, with the same output. With `[agents] wip` the read is made with `--wip`, as status reads it. `status --item --json` and a repo with `[product]` keep their own read (#2789)
