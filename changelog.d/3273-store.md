### Changed

- v2's core, build 7 (spec 166): the item cache's tables and codec, the cache, its file and mount checks (`store.files`), the kept answers and the verdict rows are `store/` modules, with `Kept`, the interface of a kept judgment; the store keeps an answer under the key its caller gives and imports no triage read, `GitHubReads` drops its unused `marker` parameter, the old modules import each name back, and no command's output changes (#3273)
