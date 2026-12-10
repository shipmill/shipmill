### Fixed

- `shipmill launchd` writes the path `--claude-token`, `--app-key` or `--anthropic-api-key` names into the job as the link it is, made absolute but not resolved, so a maintainer who switches a gate's account by repointing a symlink keeps the switch when the job is regenerated; a path with no link in it is written as before, and a key gate's sessions are denied the key file by the link's path as well as by the file it resolves to (#2560)
