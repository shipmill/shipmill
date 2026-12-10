### Changed

- The label tables in `docs/state-model.md` and the list of labels setup creates in `docs/install.md` are generated from the label registry by `python -m shipmill.label_registry docs`, and a test fails, naming the file and the command, when a block differs from what the registry writes (spec 128, S-128-9) (#2443)
