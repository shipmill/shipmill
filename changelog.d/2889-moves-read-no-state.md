### Changed

- `decision answer`, `decision note`, `goal-plan answer`, `project`, `opportunity` and spec 107's commands print the URL of what they wrote and no `state:` line after it: they read no item state after their writes, and exit 0 once those are done, so a written move no longer waits minutes on `status --item` or exits 1 when that read times out; ask `shipmill status --item <n>` for the state (D-192, #2889)
