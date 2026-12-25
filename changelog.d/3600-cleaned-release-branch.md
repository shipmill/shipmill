### Fixed

- A re-run of a release run whose CI was cancelled no longer fails `land / land` on the work branch an earlier attempt's cleanup deleted: `shipmill land` exits 0 with nothing to land, saying the next release run plans the release again, and land.yml skips its proposal, upgrade, and milestone jobs. A failed `prepare / ...` or `land / ...` job in a run of `.github/workflows/release.yml` is a release failure, whatever event started the run, so `script base-red` and the merge gate don't read the default branch as red on it; a failed `ci` job of that run still reads red (#3600)
