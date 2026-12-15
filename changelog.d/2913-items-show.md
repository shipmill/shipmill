### Added

- `shipmill items show N`, part 2 of spec 158: why an open item is not done and who moves it, from the item cache's facts and the items its links reach (one recursive query over the cache's links, to depth 20), derived with `model.derive` and placed with `model.chain`, with a `cache:` line naming the read's and the last tick's ages; `-R owner/name`, `--fresh` (read N and its drill from GitHub again), `--compare` (run `status --item N --json` beside it and print where the two disagree) and `--json`. It never runs `pr_gate.py` and prints no pull request verdict (#2913)
