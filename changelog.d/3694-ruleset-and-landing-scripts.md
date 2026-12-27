### Changed

- v2: `ruleset`, `script changelog-guard` and `script release-ready` run from v2's commands, and one reader of workflow files serves every module (spec 174). A refusal of the two scripts is now a `shipmill: …` line on stderr, still with exit 2, and both take `--json`. `script changelog-guard check` reads the whole config as the merge gate does, so a config the gate refuses stops it with exit 2. `ruleset` also reads a CI workflow whose jobs are indented by other than two spaces (#3694)
