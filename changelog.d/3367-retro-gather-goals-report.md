### Changed

- `script retro gather` and `goals report` run on one read, and print JSON when stdout is not a terminal, or lines with `--text`; a failure is JSON on stdout with its refusals, still exit 2. `goals`, `decisions` and `reviews` are always there, null when not asked for; a goal's `grew_most` is null unless it missed a lead-time target, and holds a null `measure` when no stage compares; a decision proposal's `from` and `to` are `before` and `after`. `retro.py gather` is gone: run `shipmill script retro gather` with the same arguments; `retro.py` keeps `findings`, `proposal` and `dedupe` (#3367)
- `script retro gather --decisions` reads the whole config strictly, as every moved command does: a key a release took out is refused by name until `shipmill upgrade` removes it (#3367)

### Fixed

- `script intake`'s goal report names the gather's own reason when it refuses, instead of an empty one (#3367)
