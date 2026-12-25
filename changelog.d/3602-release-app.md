### Added

- An optional `[release] app_id` lets releases land as a GitHub App of their own instead of the agents' App: `shipmill land`, `shipmill ruleset`, `init --land-as-app` and `doctor` take the App from it, and `doctor` warns while the ruleset still lets the agents' App past (spec 172) (#3602)

### Changed

- `shipmill init --caller --land-as-app` keeps the `land-environment` the release workflow already names, instead of always writing `shipmill-land` (#3602)
