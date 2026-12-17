### Changed

- `shipmill items show N` prints spec 161's one answer from the item cache: what the item is, who holds it, what is needed and by when, then its chain, the open items that keep it open (`conditions`), its hand-off's `step`, the start predicate's answer over the repo's open set (`start`, with a new `hold` clause for an open `shipmill-hold` issue, read live) and the cache's ages; JSON off a terminal and text on one, `--json` and `--text` to force either, `-v` for every field; it lists N's repo on every call, so a comment, push or finished check shows with no `--fresh` (#3046)
