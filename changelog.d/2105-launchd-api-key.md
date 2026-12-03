### Added

- `shipmill launchd install --anthropic-api-key <path>` writes the flag and the key file's absolute path (never the key) into the gate's launchd job, checks the file as the gate reads it and exits 2 before writing the plist when the gate would refuse it, and the job's rewrite fix keeps the flag (#2105)
