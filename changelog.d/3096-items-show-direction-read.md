### Fixed

- `shipmill items show` reads the direction its triage rules derive with in-process, from the `--repo` checkout's `origin/HEAD`, instead of a `uvx shipmill product show` run in the current folder on the plugin's pinned version; a missing or malformed direction now exits 1 naming the read, not 2 from inside the derivation (#3096)
