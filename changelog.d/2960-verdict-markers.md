### Changed

- Triage verdicts are written and read as spec 160's `verdict` marker: `shipmill triage verdict`, `spec open`, the pool review and the skills' templates open each verdict with its pair, every reader reads the pair and no longer the `Triage:` wording, a new `shipmill marker render <kind> key=value...` prints a pair for a session, and `shipmill gh` refuses a text holding a malformed pair with `MARKER_MALFORMED` (#2960)
