### Security

- A gate run with `--anthropic-api-key` denies its headless sessions the key file: the file's path joins each session's `sandbox.filesystem.denyRead` and `permissions.deny` as `Read` and `Edit` rules, sandboxed or not, wherever the file lives, and no `[agents.sandbox] read` entry or `sandbox:read` grant takes it out; a gate without the flag starts its sessions with the same settings as before (S-100-20) (#2108)
