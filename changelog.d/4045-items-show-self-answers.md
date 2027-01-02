### Fixed

- `items show` names the issues a pull request closes in `detail.facts.closes`, read off the graph's `closes` edges from the root, so it no longer says `[]` beside a `closes` edge; an issue's `closes` is empty, the pull requests that close it being the edges into it. Each triage state now names its own condition in `needs` when no note or walk reason says one (a `NEW` issue waits to be triaged, a `TRIAGED` one says no read names what would move it), in place of the shared "its next step" (#4045)
