### Fixed

- `land.yml`'s cleanup deletes a release's work branch only while it is at the run's own release commit: `shipmill cleanup` takes it as `--sha` and pushes the delete with a lease. A branch another run replaced meanwhile is left alone, the job's log says so, and the job passes; before, a re-run of an old run's failed jobs deleted the newer run's branch, and that release was skipped until a later run planned it again (#3800)
