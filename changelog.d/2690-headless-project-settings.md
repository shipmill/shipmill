### Changed

- A headless gate session loads the repo's settings alone (`--setting-sources project,local`), and the gate carries from the user's `~/.claude/settings.json` only its `hooks` and `permissions.deny` rules, `model`, and the `shipmill@shipmill` entry, with its `env` in the session's process environment and never in an argument `ps` shows (D-176), so no main or subagent thread loads the person's own skill listing, `CLAUDE.md` or memory; `shipmill verify` counts the user's deny rules and no longer its allow rules (spec 139, #2690)
