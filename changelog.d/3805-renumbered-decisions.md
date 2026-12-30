### Changed

- A decision a pull request claimed that was renumbered after the maintainer's answer is a change: `script specs same-approval` exits 1 and the merge gate asks again, where both used to carry the answer over to the new number. A reserved number never moves, so only an entry written with `--unreserved` meets this. A spec's criterion id that a rebase renumbered still doesn't ask (spec 177, D-257, #3805)
