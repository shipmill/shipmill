### Added

- Spec 126: `chains.py link --blocked-by` (and so `shipmill link`) adds the `text-wait` label to an issue when it prints `text only:`, and removes it when the relation it adds leaves no `Depends on` line that no blocked-by relation records; `chains.py unlink` removes it when the line it takes off was the last such line, each in the same call through the same `shipmill gh`; `setup_state.py` checks the label, and `shipmill labels` and the gate's reconcile never touch it (#2376)
