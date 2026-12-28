### Fixed

- A re-run of a release run whose work branch was deleted no longer fails `land` when another run released the same version meanwhile: it lands nothing, exits 0, and names the commit the other run's tag points at; a tag at the run's own release commit still refuses (#3721)
