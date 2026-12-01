### Changed

- github-pr-triage's `pr_gate.py` reads a pull request that would otherwise be READY as BLOCKED, exit 4, with a `behind: the head lacks origin/<base> at <sha7>` line, while its head lacks the current head of the branch it targets, so a pull request merely behind is rebased and its CI runs before it lands, and two pull requests green on stale bases no longer turn the default branch red together (#1944)
