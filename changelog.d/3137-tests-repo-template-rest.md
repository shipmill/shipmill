### Changed

- The rest of the tests that ran `git init` per test now copy a checkout built once per session: the `checkout` fixtures of `test_app`, `test_gate` and `test_gate_plugin` (imported by some 45 modules), `test_gate.gate_checkout`, `test_gate_plugin.linked`, `test_leak_push.box`, and the one-off checkouts in `test_gate_pause`, `test_gate_upgrades` and `test_contributors` (#3137)
