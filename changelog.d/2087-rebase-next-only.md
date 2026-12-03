### Changed

- github-pr-triage rebases only the next pull request in its merge order when it is behind its base, instead of every pull request behind each time the base moves, since only one lands before the base moves again; the others wait their turn unrebased and are reported as waiting, not as refused or blocked, a pull request held for another reason too is worked on as before, and the oldest answered decision lands first when nothing else orders them (#2087)
