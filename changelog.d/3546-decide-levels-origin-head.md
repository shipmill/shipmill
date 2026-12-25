### Changed

- `decide levels` reads the config at `origin/HEAD` by default, not the working tree's, as `decide classify` does, so a branch that sets a level is answered with the level it would replace. `--ref` still names another commit (#3546)
