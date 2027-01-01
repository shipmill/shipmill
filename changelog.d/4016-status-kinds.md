### Breaking

- `shipmill status --json` gives each entry of `unread` and `skipped` as an object with its `part`, the `sections` it leaves incomplete, its `count` and the words in `what`, no longer as a string (#4016)

### Changed

- `shipmill status --json` can be used without reading its prose (#4016): each of `machinery`'s problems and notices has a `kind` and its items in `refs`; a step has its item's `url`, and an `answer` step has in `question` the command that prints the question; each item says in `outsider` whether an outsider opened it
- `shipmill status` lists accepts after every other step, so a question is never cut off behind them (#4016)
- `shipmill status --text` prints each item's title, except that of an item an outsider opened, and says nothing twice: one link per step, no split the summary already gives, no folded count, and one line for all config upgrades on offer (#4016)
