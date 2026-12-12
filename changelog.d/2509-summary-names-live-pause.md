### Fixed

- `shipmill status --summary` names the gate's pause, on the gate line and in `--json`'s `pause`, while its `GATE_PAUSED` row holds, whatever the last tick was: a `QUIET` tick between two `PAUSED` ones no longer reads as an idle gate (D-179, amending S-091-15) (#2509)
