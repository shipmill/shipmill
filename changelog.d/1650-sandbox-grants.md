### Added

- `shipmill gate --sandbox` reads a headless launch's item's `sandbox:<kind>` labels at each launch and opens a kind `[agents.sandbox.grant]` declares for that launch alone, only when the label's newest `labeled` event is by a user with write access or above, never a bot or the gate's App; the tick's line and `tick.json` name each label as `sandbox grant #<n>: <kinds> by @<login>`, `sandbox grant refused: <label> by <actor>` (`by unknown` for an unread event), or `sandbox grant: <label> declares nothing`, and nothing of the grant is kept in the state directory (#1650)
