### Added

- Claims: an issue or pull request is claimed by a ref, `refs/shipmill/claims/<N>`, pointing to a claim commit on the empty tree that names its holder and lease; a take creates the ref, and a renewal, take-over, or release moves it with GraphQL `updateRefs` from the tip read, so of two writers exactly one wins and the other reads it as taken, with no issue, comment, label, or pull request written (#1701)
