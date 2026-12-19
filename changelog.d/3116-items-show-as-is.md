### Changed

- `shipmill items show` answers from the item cache as it is by default: no list read and no separate hold read, only a row or listing the cache doesn't have is read, and its `cache` names when the repo was listed and when each row was read, in JSON and text; `--fresh` reads the list, the item, its links and the holds from GitHub, and the skills pass it where they act on the answer (#3116, D-211)
