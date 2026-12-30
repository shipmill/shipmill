### Breaking

- `script decisions add` in a repo with no decisions log starts the folder `docs/decisions/`, a file for each entry (`docs/decisions/D-1.md`), with `docs/decisions.md` as its page, where it used to start a single file. An older shipmill sees no decision there, so update the plugin and each pinned version first. A repo whose log is one file keeps it: `add` appends there as before, and every command reads it (spec 177, #3804)

### Added

- The decisions log can be the folder `docs/decisions/`, a file for each entry named by its id, so two pull requests that each add one no longer conflict. Every reader takes either form, `--file` and `--decisions` included, and a single file given there leads to the folder once its entries moved. `script decisions check` refuses entries in both forms, a file whose name isn't its entry's id, and a file with more than one entry (#3804)
- `script decisions split` turns a single-file log into the folder, each entry byte for byte. It runs only when you run it. **Before a split lands, update every shipmill that reads the repo**: the plugin, each pinned version, and a gate session already running. An older one reads the log as empty and says nothing: its `decide classify` names no decision, so its merge gate judges pull requests without them. `split` prints this too (#3804)

### Changed

- A pull request that changes a file under `docs/decisions/` can't earn a lower level, as one that changes `docs/decisions.md` can't (#3804)
