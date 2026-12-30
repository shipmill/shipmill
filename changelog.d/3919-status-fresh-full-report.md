### Changed

- D-261 records that the full report, which reads the goals whole, is `shipmill status --fresh`, and that plain `status` shows the goals, plans and stalled chains as the last full read recorded them, naming their age; it refines D-165's clause on the full report. The shipmill-setup and github-ship-watch skills and `docs/gate-walk.md` now say so, and say which runs write `report.json` (#3919)
