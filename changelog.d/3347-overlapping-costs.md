### Fixed

- Call ledger: a GraphQL call is charged the drop in remaining points only when no other call moved the bucket's record while it ran, so overlapping calls are no longer charged the same points; otherwise its cost is unknown (#3347)
