### Removed

- `shipmill status --item`, `shipmill queue` and `shipmill status --summary` are gone (spec 161, D-205): each exits 2 naming what to run instead, `shipmill items show N` (or `items show G-n`), `shipmill gate owner/name --dry-run --walk` and `shipmill status`. `items show --compare` and `watch_state.py`'s `--item`, `--open-items` and `--triage-out` go with them, and the skills and docs read `items show` instead
