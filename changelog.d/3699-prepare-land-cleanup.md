### Changed

- v2: `prepare`, `land` and `cleanup` run from v2's commands (spec 174). `prepare` and `land` read the config strictly: a key or a table v2 no longer reads (`min_soak_days`, `[notices]`, `[roadmap]` and the others `shipmill upgrade` removes) stops them with exit 2 and is named, before anything is pushed. `cleanup` reads no config, so it deletes the work branch whatever state the config is in. `land` runs only in a GitHub Actions job, with the job's own token (#3699)

### Fixed

- `land` reads everything that can stop a release before its first push: a changelog with no section for the version, a `pyproject.toml` it can't name on PyPI, or a job without `gh` used to stop it after the tag was out, with no GitHub release (#3699)
- `land` goes on when its push of the release commit, or of the commit that syncs `main`, landed although git reported an error, instead of leaving a release commit with no tag or failing on its own changelog section (#3699)
- A publish run `land` can't read now names the workflows still to start and the commands that start them, as every other failed wait for the publish does (#3699)
