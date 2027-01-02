### Changed

- `link`'s item read judges an item's waits-on comments from its facts (`item_text.facts_waits` and `facts_own_waits`), and the pool review reads its record's decision notes from typed comments (`triage_text.comment_notes`), no longer through GitHub's raw comment nodes; `shipmill link`, `chains` and the pool review's declines read the same as before, and the unused `holding_waits` is gone (#3430)
