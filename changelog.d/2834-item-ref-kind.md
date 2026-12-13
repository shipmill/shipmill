### Changed

- Spec 153: an issue or pull request is named by one reference, `model.ItemRef`, compared case-blind on its repo, and its kind by one `model.Kind`; `shipmill queue --json` lists an item it waits on once when a note names it under two spellings of its repo, and every other output, `link`'s and `unlink`'s refusals and the pool review's record among them, is unchanged (#2834)
