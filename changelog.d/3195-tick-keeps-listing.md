### Changed

- A real `shipmill gate` tick keeps its own list read as the item cache's listing, so `shipmill items show N` without `--fresh` answers as of the last tick with no list read of its own; a dry run keeps nothing, and a cache that can't be written fails no tick and is named in the tick's journal line (#3195)
