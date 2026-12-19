### Changed

- The watch's reader of `.github/shipmill.toml` (its environments, autonomy levels, `[agents]` table and `[product]` home and repos) moved as it was into `shipmill.config`, and `shipmill items show` reads `[autonomy] land` and `[product] home` through it without importing the watch; the watch re-exports every moved name (#3115)
