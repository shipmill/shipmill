### Changed

- The pool review reads an item's depends, trusted holds, newest trusted verdict and covered part through typed forms of those rules (`said_depends`, `trusted_said_holds`, `said_verdict`, `part_covered`), which the node rules now delegate to, instead of rebuilding GitHub nodes from its typed items, so `PoolComment.node`, `PoolItem.node` and `PoolItem.depends_node` are gone; the triage text's `triage_verdict` drops the triage marker it no longer read since spec 160. `pool review` and `state triage` print the same output (#3430)
