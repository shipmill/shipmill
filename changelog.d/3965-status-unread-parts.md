### Changed

- `shipmill status --json` says beside its verdict whether every part of the facts was read: `complete` and `unread`, the parts no read on this host ever covered, as the `facts` line names them. An IDLE with such a part says `nothing to do in what was read` and names `status --fresh` for the rest, in place of a bare `nothing to do`. A full kept read and `--fresh` read as before (#3965)
