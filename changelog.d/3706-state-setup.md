### Changed

- v2: `state setup` runs from `commands/` and reads the config through `policy` alone, so a config another command refuses is refused here too, with its fix. Its JSON is one object with the rows in it. `--fix` writes the missing labels, the plugin's lines of `.claude/settings.json` and the branch setting, and nothing at all when `[agents]` names no identity (#3706)

### Fixed

- `state setup` reports `CHANGELOG_RULES` for a config whose `[changelog]` is an inline table too (#3250)
