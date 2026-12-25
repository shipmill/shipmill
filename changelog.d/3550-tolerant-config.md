### Changed

- `shipmill window`, `shipmill roles` and `shipmill gh pr merge` go on past a config key shipmill doesn't read, or has removed, on the default branch, as `decide classify` does: the key is dropped and named, in the command's `refused` list or on the merge's stderr. `roles --config` still refuses it (D-234, #3550)
- A mistyped name of the table `[decisions]` or `[land.window]`, such as `[decision]` or `[lnad.window]`, stops the commands the merge gate runs and the merge, since its levels or its hours would be lost unseen. An unknown key of `[land.window]` still does. Each refusal names the key and what it was probably meant to be (D-234, #3550)

### Fixed

- One unknown or removed config key no longer stops the merge gate in a repo with a land window, nor the merge of a pull request the gate reads READY (#3550)
- `roles`, `autonomy`, `decide levels` and `decide classify` no longer end in `INTERNAL` when their text form names a removed key (#3550)
