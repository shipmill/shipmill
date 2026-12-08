### Fixed

- `pr_gate.py` carries an answer over a rebase that only renumbered the `D-n` the pull request claims when main also changed a file citing it: git's merge of the answered head may conflict only in the decisions log, and a file differing from it only where the pull request's own lines cite the moved id, written as the id it moved to, reads the same; a changed line beyond the id, a line citing another decision, or one of main's lines renumbered still asks again (#2389)
