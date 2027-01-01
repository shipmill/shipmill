### Fixed

- `shipmill status` and `shipmill factory` no longer say the gate has no App where `[agents] identity = "host"` chose to go without one, and under `identity = "none"` they say the gate's sessions stop at their first write and give the same fix as the watch and `state setup` (#3979)
