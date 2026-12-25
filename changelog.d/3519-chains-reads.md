### Changed

- `shipmill script chains show`, `impact`, `stalled` and `path` run from `shipmill.commands`. Their JSON is one object with `ok` and `command`: `rows` as before, `notes` for what GitHub refused to give, `outcome` (`clear` or `action`) on `show` and `stalled`, `days` on `stalled` and `milestone` on `path`. They print JSON unless stdout is a terminal or `--text` is given, a refusal is the object every command prints, and `path` over a milestone with nothing open prints no rows as JSON. Row fields and exit codes are as they were, save an unexpected error, which is `INTERNAL` and exits 1 (#3519)

### Fixed

- `shipmill state watch` names what stopped its chain walk: an unexpected error is a CHAIN_UNREADABLE row with the error's type and message, its traceback on stderr (#3519)
- `shipmill link`, and a pool's take, report a link that ends in any unexpected error as failed, exit 1 with its traceback, where one other than an `OSError` stopped the whole command (#2858)
