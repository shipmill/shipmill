### Fixed

- The gate's launch now times out its `claude plugin list --json` reads (the plugin check, the hook self-test, and the `[agents] verify` check) and its marketplace read after the same 120 s the switch's plugin read and uvx probe get, so a hung `claude` is reported as a failed plugin read instead of holding the tick; spec 031 marks S-031-24 dropped by D-164, with its `--plugin-dir` part kept as S-031-31 (#2594)
