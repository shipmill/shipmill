### Fixed

- `shipmill gate --sandbox` and doctor's sandbox row: a `permissions.defaultMode` other than `default`, `plan`, or `dontAsk` in the checkout's `.claude/settings.json` or `.claude/settings.local.json` or in `~/.claude/settings.json`, such as `bypassPermissions` or `acceptEdits`, now fails the tick as a widening settings key, where it passed before (#2028)
