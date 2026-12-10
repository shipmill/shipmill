### Fixed

- The install guide, the agent-modes design note and spec 100 say `shipmill launchd` writes a `--claude-token` or `--anthropic-api-key` path made absolute with a symlink in it kept, not resolved, as it does since #2560; a spec 100 test no longer fails on a host whose home folder is a symlink (#2560)
