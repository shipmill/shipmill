### Added

- `shipmill status --json` gives the summary as fields, so a script needs no regular expression and no `items show` per number: each of `reasons` names its `holder`; `items` lists every open issue and pull request with its `number`, `kind`, `title`, `state`, `holder` and `why`, the reason the gate's walk gives; and `release` has the `version`, `commits_since`, `state` and `problems` of the repo line. An item no kept read has placed yet says so with a null `state`. Every key there was stays as it was, and the default run makes no read more (#3235)
