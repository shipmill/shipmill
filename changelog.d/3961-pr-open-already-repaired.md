### Changed

- `shipmill pr open --repairs <url>` refuses, before pushing or opening anything, a failed run an open pull request of the repo already repairs by its `item repairs=` pair, with ALREADY_REPAIRED naming that pull request, as `revert open` does; the same workflow run counts whether given as its run's, a job's or a check run's URL, and a run a closed pull request repaired opens as before (#3961)
