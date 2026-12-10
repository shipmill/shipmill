### Fixed

- The gate never reads a pull request that conflicts with the default branch as idle: it hands it to a session again once `[agents] retry_hours` pass after its hand, whatever happened on it, instead of waiting `idle_days`; `status --item` names that hand and its time, and github-pr-triage's session rebases a conflicting pull request or writes on it why it can't (D-168) (#2590)
