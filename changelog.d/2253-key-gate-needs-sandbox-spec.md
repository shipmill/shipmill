### Changed

- Spec 100 (a gate's API credit) adds S-100-21 to S-100-24 and D-136: `shipmill gate` and `shipmill launchd install` refuse `--anthropic-api-key` without `--sandbox`, since an unsandboxed session's Bash can still read the key file; the spec is `approved` again until they are built (#2253)
