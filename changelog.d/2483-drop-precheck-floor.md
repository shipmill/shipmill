### Changed

- `shipmill gate` no longer runs the change check every 60 minutes on a quiet repo: it runs only for a pre-check move, a pending one, or a gate-side change, and the sweep (`[agents] sweep_hours`) is the floor; a gate whose last change check found a pull request or an idle hand waiting on another repo's item keeps the 60-minute check while it waits, recorded as `outside` in `precheck.json` (D-156) (#2483)
