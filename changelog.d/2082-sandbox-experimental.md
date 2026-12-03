### Changed

- `shipmill gate --sandbox` and `shipmill launchd --sandbox` say the flag is experimental, since a session under it can't reach GitHub yet (#2079, #2080): in their help, in one stderr line when the flag is passed, and on doctor's `sandbox` row, with `docs/install.md`, the setup skill and spec 087's Rollout saying the same; the flag works as before (#2082)
