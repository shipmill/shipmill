### Added

- `shipmill status --summary --json` carries `text`, the exact output `status --summary` prints for the same read at the same time (its trailing newline included), so a tool that shows the summary and acts on its state runs the command once; every other key keeps its shape (S-091-13) (#1885)
