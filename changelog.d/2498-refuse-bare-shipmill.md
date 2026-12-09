### Changed

- The plugin's delivery hook refuses a bare `shipmill` in every repo, with or without a config, and gives the line to run instead, `uvx shipmill==<plugin version>` with the same arguments; a new SessionStart hook says when the `shipmill` on PATH is another version than the plugin's; the README, `docs/install.md`, and `docs/gate-walk.md` run the CLI as `uvx shipmill==<plugin version> <command>` with no global install, keeping `uv tool install shipmill` for use without the plugin (D-159) (#2498)
