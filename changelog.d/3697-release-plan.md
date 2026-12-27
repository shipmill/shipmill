### Changed

- v2: `settle-minutes`, `plan`, `milestones`, `propose`, `close-proposal` and `close-milestone` run from v2's commands (spec 174). They read the config strictly: a key or a table v2 no longer reads (`min_soak_days`, `[notices]`, `[roadmap]` and the others `shipmill upgrade` removes) stops them with exit 2 and is named, where `plan` used to go on without it, so a repository that still has one releases nothing until it is removed. `milestones` prints JSON off a terminal, and `--text` gives its lines. `propose`, `close-proposal` and `close-milestone` write only in a workflow's job, with the job's own token (#3697)

### Fixed

- The release planner no longer takes a marker pasted into a person's comment for the App's own in a thread where the App has written nothing (#3645)
- `propose` and `close-proposal` find a release or deploy proposal only among the issues the App or `github-actions[bot]` opened, so an issue a person opens with the same marker is left alone. A proposal opened under a person's login is no longer found, and the next run opens its own (#3008)
