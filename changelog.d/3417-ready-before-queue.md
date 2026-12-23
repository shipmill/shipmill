### Fixed

- Under `land = "propose"`, a pull request labelled `shipmill-ready` that is also in the land window's queue waits on a person's merge (`TO_MERGE`) instead of reading `LAND_DUE`, which handed it to an agent's session (#3417)
