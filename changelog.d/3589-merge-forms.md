### Fixed

- `shipmill gh` as the App, and under `--product`, holds every form of a merge to the merge's checks: any form but `gh pr merge` is refused before any token, naming it, and so are a direct write to the default branch or a `release/` branch and a call that can't be read for certain. Reads and other writes run as before (#3589)
