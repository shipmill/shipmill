### Added

- `shipmill budget spend` sums what shipmill's own gh calls spent of GitHub's limits on this host: calls, GraphQL points, REST requests, refusals and time waited, by caller, command or bucket, over up to the 7 days its call ledger keeps (spec 155) (#3355)

### Changed

- The `shipmill` console script starts at `shipmill.commands.entry`, which runs a command moved to v2's core without loading the old CLI; every other command runs as before, and `shipmill --help` lists both (spec 169, D-224) (#3355)
