### Changed

- `shipmill gate` takes up a maintainer's answer within `--check-every` minutes, not up to `--every`: when the pre-check sees the newest issue or pull request move inside the `--every` window and no session of the gate works, one REST read of the repo's newest comment tells who moved it, and a comment by an owner, member, or collaborator other than the gate's writer runs the change check on that tick; every other move keeps the window. `precheck.json` keeps the gate's `writer`, and one written before loads without it (D-146, S-103-25 to S-103-30) (#2209)
