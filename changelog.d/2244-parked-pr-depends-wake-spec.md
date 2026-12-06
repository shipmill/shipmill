### Changed

- Spec 092 (parked work wakes) also wakes a pull request parked on a `Depends on` line: the change check reads the items those lines name, in the same GraphQL queries as idle hands' `waits`, so the pull request is handed within the change check's 60-minute floor after its hold closes, not on the next sweep; S-092-17 and S-092-18, and D-135 refining D-111 (#2244)
