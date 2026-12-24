### Changed

- The rules of the watch's other tiers, its host rows and its direction, upgrade and operate rows (`shipmill.state.watch`) stand in `domain`, and the reads they need in `forge` and `store`. Every row reads and prints as before. The regular-expression readers of `.github/shipmill.toml` for Python 3.10 that only the watch held are gone: nothing ran them, since the package needs Python 3.14 (spec 169) (#3373)
