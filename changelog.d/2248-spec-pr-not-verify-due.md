### Fixed

- `triage_state.py` no longer reads an issue with a `## Check` VERIFY_DUE once only its spec pull request merged: a merged pull request whose body starts with a `Spec for #N` line naming the issue ends the spec hold as before, but is no build of it, so the issue reads by its newest triage verdict (NEEDS_PR for an **implement**) until another pull request merges (#2248)
