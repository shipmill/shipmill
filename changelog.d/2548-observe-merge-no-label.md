### Fixed

- `shipmill status --item` under `[autonomy] land = "observe"` no longer tells the maintainer to wait for the `shipmill-ready` label before merging: no session reviews or labels a pull request there, so `merge:` names the maintainer and the merge command alone (#2548)
