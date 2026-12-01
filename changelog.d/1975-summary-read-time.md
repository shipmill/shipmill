### Fixed

- `shipmill status --summary` and `shipmill queue` start the intake read of their open items beside the repo view and the landing branch's fetch instead of after them, about a second off each run; a goal id's `status --item` still waits for the fetch (#1975)
