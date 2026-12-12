### Fixed

- In a repository with no workflow on `pull_request`, `pull_request_target`, or `merge_group`, a reviewed pull request that ran no checks no longer reads `needs attention` while the gate hands it to sessions with nothing to do: `pr_gate.py --park` parks it for the maintainer as it parks exit 7, its `parked:` line naming the missing pull-request CI and its verdict still PENDING, so `status --summary` and `queue` count it under `waits on you`, and `status --item` names the cause in `doctor`'s words with both clears, add pull-request CI or merge it by hand (D-178) (#2712)
