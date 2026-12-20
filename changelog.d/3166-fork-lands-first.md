### Fixed

- Landing: a fork's pull request whose workflow run a maintainer approved, at a head that holds its base's tip, now lands before any other: while it is open, not a draft, not conflicting, waiting on no person, with no failed check and with an approved `pull_request` workflow run at its head, `pr_gate.py` reads every other pull request into that base that would otherwise be READY as QUEUED, exit 10, with a `queued: fork #N lands first: ...` line and code `FORK_FIRST`, and asks no branch update, so no landing sends the fork behind again and onto a new approval (D-218) (#3166)
