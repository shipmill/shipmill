### Added

- `shipmill history --chart FILE [--since WHEN] [--fleet]` writes a gate's load as an SVG from the journals spec 113 keeps: lanes for tick reads, sessions, and pauses up to 2 days, one row per gate with `--fleet`, a gate-by-hour heatmap over 2 days, coloured by state, with a totals line per gate, tooltips, and light and dark fills (spec 115) (#2025)
