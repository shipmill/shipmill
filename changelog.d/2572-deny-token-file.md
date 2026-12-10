### Security

- A headless gate session is denied the Claude token file (spec 035) wherever it lives: the path `--claude-token` names and the file it resolves to join `sandbox.filesystem.denyRead` and the `Read`/`Edit` rules of `permissions.deny`, sandboxed or not, after every `[agents.sandbox] read` entry and grant, as a Console API key file already was; before, a token outside `~/.config/shipmill`, or `~/.config/shipmill/claude-token` linked to a file elsewhere, stayed readable (#2572)
