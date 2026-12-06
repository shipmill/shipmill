### Added

- `deploy = "push"` in `[environments.<name>]` declares an environment whose workflow deploys each push: `shipmill operate` checks its health on the current deployment's commit, reports it as `<ref>@<sha7>`, and records the same health statuses as for a tagged environment, while nothing is promoted to it or caught up; a tag environment whose deployment runs a branch now suggests the key (#2316)
