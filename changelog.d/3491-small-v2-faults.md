### Fixed

- Triage: a request grouped into another repo's item first and an opportunity of its own repo second reads as grouped into its own repo's (#3491)
- Markers: the App's markers count when `--bot-login` spells its login in another case (#3491)
- State watch: a base branch reading takes the 64-digit commit id of a SHA-256 repository, and an age is never negative (#3491)
- Goals report and state intake: incidents are counted by the config's `[operate] incident_label`, read at `origin/HEAD`, not always by `incident` (#3491)
- Retro: a kept week is measured again when a rule it counts by changes, such as whom to trust (#3491)
- Doctor: the `claim_minutes` check reads the launchd job's `StartInterval`, not a `--every` that nothing reads (#3491)
