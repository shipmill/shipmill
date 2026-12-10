### Changed

- shipmill-setup's `setup_state.py --fix` creates the `revert` label with the label registry's description, "Backs out merges that turned the default branch red (spec 079)", as `shipmill revert` does; a label it created before keeps its old description. A test now holds every skill script's label constants and `--…-label` defaults, and the labels `setup_state.py` creates with their colors and descriptions, to the label registry (spec 128) (#2441)
