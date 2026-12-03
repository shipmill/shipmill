### Fixed

- With `[land.window]` and `spacing_minutes` above 0, the watch now reads the head of the land queue `LAND_DUE` once the spacing has passed: it judges `last_held_merge` plus `spacing_minutes` on its own clock instead of comparing its now with `next_merge`, which `shipmill window` stamps with its own later now, so the head no longer reads `LAND_QUEUED` forever. A `shipmill window --json` without `spacing_minutes` or `last_held_merge`, or with either malformed, stops the watch (#2089)
