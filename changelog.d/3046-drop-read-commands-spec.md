### Changed

- Spec 161 drops `shipmill status --item`, `shipmill queue` and `shipmill status --summary` rather than moving them onto the item cache (D-205, superseding D-200), with `items show`'s `schema` 1 output and its `--compare`: `items show N` becomes the one item command, with `start`, `conditions` and `step`, which the skills read, and the skills switch to it, to `gate --dry-run --walk` and to `shipmill status`. Spec 091 (`status --summary`) is stopped; the criteria of earlier specs that checked a dropped command are marked dropped when it is deleted (#3046)
