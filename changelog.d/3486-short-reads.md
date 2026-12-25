### Fixed

- A deleted or moved issue no longer fails the triage read when it is a self-found issue whose reactions the read asks for: it drops out, as any other issue read by number does. The watch now reads every open pull request instead of the first 100, and refuses a list of 1000 or more, which `gh` may have cut (#3486)
