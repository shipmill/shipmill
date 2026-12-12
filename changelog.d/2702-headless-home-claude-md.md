### Fixed

- A headless gate session no longer loads the user's own `CLAUDE.md` files or auto-memory: the gate's `--settings` sets `claudeMdExcludes` for the home's `.claude/**` and `CLAUDE*.md` and `autoMemoryEnabled: false`, since a gate's workspace under the home reached `~/.claude/CLAUDE.md` through the parent-folder walk and `--setting-sources` doesn't switch auto-memory off (#2702)
