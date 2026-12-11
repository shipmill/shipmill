### Removed

- shipmill writes and reads no state labels (spec 131, D-154): `shipmill labels` is gone, no gate tick reconciles the `holder:`, `step:` and `zone:` labels or reads or writes `labels.json`, and the label registry and the docs' label tables no longer list them; delete those labels from a repository by hand once this release is out (#2419)

### Deprecated

- `[agents] state_labels` is read by nothing: a config that sets it still loads, `shipmill doctor` warns naming the key and to delete it, `shipmill deprecations` lists each repo that still sets it, and a value that isn't a boolean is still refused (#2419)
