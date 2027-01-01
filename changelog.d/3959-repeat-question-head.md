### Fixed

- `state watch` no longer reads a pull request's question asked again at a new head as answered by the answer to the older one: like the merge gate, it counts an earlier repeat's answer only at the same head, so it lists the pull request as waiting on a decision rather than under PRS_OPEN (#3959)
