### Fixed

- `shipmill revert open` run again by another session after a failure finishes the job: it keeps the origin lines of the pull request the first run opened and reopens the issues that are left. A refusal to open the pull request keeps its own advice (#3584)
