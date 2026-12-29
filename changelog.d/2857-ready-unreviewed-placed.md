### Fixed

- Under `[autonomy] land = "propose"`, `shipmill state watch`, `shipmill status` and `shipmill items show` no longer tell you to merge a `shipmill-ready` pull request the merge gate reads UNREVIEWED (an agent's code pull request with no review record naming a writer at its head): the watch asks the gate's own review check and lists it in `PRS_OPEN`, so a session reviews and records it first (#2857)
