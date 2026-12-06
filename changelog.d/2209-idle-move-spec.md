### Changed

- Spec 103 (a gate acts on a change within minutes) is amended so that a comment by an owner, member, or collaborator other than the gate's writer, seen by the pre-check while no session of the gate works, runs the change check on that tick instead of waiting out the `--every` window; every other move keeps the window, one REST read tells who commented, and D-136 refines D-118 (S-103-25 to S-103-30) (#2209)
