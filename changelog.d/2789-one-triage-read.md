### Changed

- `shipmill status --item` (its text form), `status --summary`, and `queue` run triage_state.py once: they take the open issues from the read `watch_state.py` makes anyway, which it writes to the file `--triage-out` names, instead of running triage_state.py again with the same flags; on shipmill/shipmill one `status --item` made 61 gh calls, 38 of them GraphQL, where it made 84 and 53, with the same output. `status --item --json` and a repo with `[product]` keep their own read (#2789)
