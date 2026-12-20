### Changed

- Specs 158 and 161 amended so no workflow needs `shipmill items show --fresh` (D-216): shipmill's own writes update the item cache in place from what they wrote (write-through), so `items show N` shows them at once with no read; `shipmill claim N --build` checks a build's start live before a session outside the gate takes it, and `shipmill progress N --holds` writes a status comment's still-open list from a live read; `--fresh` becomes a debugging read that reads everything live, and the skills stop naming it (#3187)
