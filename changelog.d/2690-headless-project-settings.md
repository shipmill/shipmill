### Changed

- A headless gate session loads the repo's settings alone (`--setting-sources project,local`), and the gate carries from the user's `~/.claude/settings.json` only its `hooks` and `permissions.deny` rules, `model`, `env`, and the `shipmill@shipmill` entry, so no main or subagent thread loads the person's own skill listing, `CLAUDE.md` or memory; `shipmill verify` counts the user's deny rules and no longer its allow rules (spec 139, #2690)
