### Fixed

- Landing: a fork's approved pull request now holds every other landing into its base only when `pr_gate.py` would read the fork itself READY, or PENDING only on its running checks, so a fork refused, blocked, asked about, `never`, or unreviewed no longer stops the repo, and `shipmill gh pr merge` refuses a pull request held behind such a fork with code `FORK_FIRST` and no land-window `queued_label`, so the watch no longer hands it as LAND_DUE again and again; the fork's workflow runs are read on every page (D-219) (#3258)
